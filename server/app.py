from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import math
import os
import random
import sys
import threading
import time
import warnings
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import uvicorn
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agrisense import ANALYTICS, DATA_RAW, LAKE, MODELS, PROCESSED, SAMPLES, rules, warehouse  # noqa: E402
from agrisense.alerts import Notifier  # noqa: E402
from agrisense import bigdata, gsheets  # noqa: E402
from agrisense.anomaly import AnomalyDetector  # noqa: E402
from agrisense.knowledge import BIG_DATA_SOURCES, CROP_NAMES, LEAF_INFO  # noqa: E402
from agrisense.leaf_features import extract  # noqa: E402
from agrisense.models import CROP_FEATURES, YIELD_FEATURES, load_or_train  # noqa: E402

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # simulator still works without pyserial
    serial = None

STATIC = Path(__file__).resolve().parent / "static"
CAL_FILE = ROOT / "data" / "calibration.json"
FIELD_FILE = ROOT / "data" / "field.json"           # field location (set on the dashboard's weather card)
STREAM = LAKE / "sensor_stream"
INTERVAL = 2.0
ARDUINO_HINTS = ("arduino", "ch340", "ch341", "usb-serial", "usb serial", "wch", "ftdi", "cp210", "ttyusb", "ttyacm")


# =================================================================== hub
class Hub:
    def __init__(self):
        self.history: deque[dict] = deque(maxlen=1800)
        self.latest: dict | None = None
        self.source = "starting"
        self.port = None
        self.boot = None
        self.clients: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.crop = "rice"
        self.rain_24h = None
        self.loc = {"lat": 12.97, "lon": 77.59}
        try:
            self.loc.update(json.loads(FIELD_FILE.read_text()))
        except Exception:
            pass
        self.stored = 0
        self.cal = {"dry": 1015, "wet": 350}
        if CAL_FILE.exists():
            self.cal.update(json.loads(CAL_FILE.read_text()))
        self._buf: list[dict] = []
        self.lock = threading.Lock()
        self.detector = AnomalyDetector()
        self._fitting = False
        self.notifier: Notifier | None = None
        self.missing_streak = 0

    # ---------------------------------------------------------------- ingest
    def ingest(self, raw: dict, source: str):
        now = datetime.now()
        # accept both firmware formats: short keys (air_t, hum, soil_t, soil_raw)
        # and long keys (air_temp, humidity, soil_temp, soil_moisture)
        raw = dict(raw)
        for short, long in (("air_t", "air_temp"), ("hum", "humidity"), ("soil_t", "soil_temp")):
            if raw.get(short) is None and raw.get(long) is not None:
                raw[short] = raw[long]
        self._seq = getattr(self, "_seq", 0) + 1
        raw.setdefault("node", "field-01")
        raw.setdefault("seq", self._seq)
        r = {k: raw.get(k) for k in ("node", "seq", "air_t", "hum", "soil_t", "soil_raw")}
        r["ts"] = now.strftime("%Y-%m-%d %H:%M:%S")
        r["t"] = time.time()
        r["source"] = source
        with self.lock:
            hist = list(self.history)
        sr = r.get("soil_raw")
        board_pct = raw.get("soil_moisture") if sr is None else None
        check = dict(r, soil_raw=0) if board_pct is not None else r  # no raw value to range-check
        r["flags"] = rules.quality_flags(check, hist)
        if sr is not None:
            r["soil_pct"] = rules.soil_pct(sr, self.cal["dry"], self.cal["wet"])
        elif board_pct is not None:  # firmware already converted moisture to %
            r["soil_pct"] = round(min(100.0, max(0.0, float(board_pct))), 1)
        else:
            r["soil_pct"] = None
        r["soil_band"] = rules.soil_band(r["soil_pct"]) if r["soil_pct"] is not None else None
        t, h = r.get("air_t"), r.get("hum")
        r["dew_point"] = rules.dew_point(t, h) if t is not None and h is not None else None
        r["vpd"] = rules.vpd_kpa(t, h) if t is not None and h is not None else None
        recent = [x["hum"] for x in hist[-30:] if x.get("hum") is not None] + ([h] if h is not None else [])
        humid_frac = sum(1 for v in recent if v >= 90) / len(recent) if recent else None
        r["disease_risk"] = rules.disease_risk(t, h, r["soil_pct"], r.get("soil_t"), humid_frac, self.crop)
        r["irrigation"] = rules.irrigation_advice(r["soil_pct"], t, h, self.crop, self.rain_24h)
        r["soil_temp_note"] = rules.soil_temp_advice(r.get("soil_t"))
        # ML anomaly detection (robust covariance model trained on the warehouse history)
        is_anom, score, reason = self.detector.score(r, hist[-1] if hist else None)
        r["anomaly"], r["anomaly_score"], r["anomaly_reason"] = is_anom, score, reason
        if is_anom:
            r["flags"].append(f"anomaly: {reason}")
        self._check_alerts(r)
        with self.lock:
            self.history.append(r)
            self.latest = r
            self._buf.append(r)
            if len(self._buf) >= 1:        # write every reading straight away, so nothing is lost if the app is stopped
                self._flush()
        self.broadcast({"type": "reading", "data": r, "status": self.status()})
        if self.detector.needs_refit() and not self._fitting:
            self._fitting = True
            threading.Thread(target=self.refit, daemon=True).start()

    def refit(self):
        try:
            with self.lock:
                if self._buf:
                    self._flush()
            if self.detector.fit(warehouse.recent(3000)):
                print(f"[anomaly] model retrained on {self.detector.trained_on} readings")
        finally:
            self._fitting = False

    def _check_alerts(self, r):
        n = self.notifier
        if n is None:
            return
        sim = r["source"] == "simulator"
        missing = [k for k in ("air_t", "hum", "soil_t") if r.get(k) is None]
        self.missing_streak = self.missing_streak + 1 if missing else 0
        if self.missing_streak == 3:
            n.raise_alert("device", "critical", "Sensor not responding",
                          f"No data from {', '.join(missing)} for 3 readings in a row. Check the wiring.", sim)
        irr = r.get("irrigation") or {}
        if irr.get("level") == "alert":
            n.raise_alert("irrigation", "warning", irr["action"], irr["reason"], sim)
        for d in r.get("disease_risk") or []:
            if d["level"] == "High":
                n.raise_alert("disease", "critical", f"High {d['name'].lower()} risk",
                              f"Score {d['score']}/100 at {r['air_t']} °C and {r['hum']}% humidity. "
                              f"{d['crops']}: {d['why']}", sim)
        if r.get("anomaly"):
            n.raise_alert("anomaly", "warning", "Unusual sensor reading", r["anomaly_reason"], sim)

    def telegram_status(self) -> str:
        r = self.latest
        if not r:
            return "No readings yet."
        fmt = lambda v, u: "no data" if v is None else f"{v}{u}"
        risks = [d for d in r.get("disease_risk") or [] if d["level"] != "Low"]
        lines = [f"🌱 *AgriSense field status* ({'Arduino' if r['source'] == 'arduino' else 'simulator'})",
                 f"🌡 Air: {fmt(r['air_t'], ' °C')}   💧 Humidity: {fmt(r['hum'], '%')}",
                 f"🟫 Soil moisture: {fmt(r['soil_pct'], '%')}   Soil temp: {fmt(r['soil_t'], ' °C')}",
                 f"🚿 {(r.get('irrigation') or {}).get('action', '-')}",
                 "🦠 " + (", ".join(f"{d['name']} ({d['level']})" for d in risks) if risks else "Disease risk low"),
                 f"_{r['ts']}_"]
        return "\n".join(lines)

    def _flush(self):
        rows, self._buf = self._buf, []
        try:
            warehouse.insert_readings(rows)
        except Exception as e:
            print("[warehouse] write failed:", e)
        by_date = {}
        for r in rows:
            by_date.setdefault(r["ts"][:10], []).append(r)
        for date, rs in by_date.items():
            d = STREAM / f"date={date}"
            d.mkdir(parents=True, exist_ok=True)
            f = d / "readings.csv"
            new = not f.exists()
            with f.open("a", newline="") as fh:
                w = csv.writer(fh)
                if new:
                    w.writerow(["ts", "node", "seq", "source", "air_t", "hum", "soil_t", "soil_raw",
                                "soil_pct", "dew_point", "vpd", "flags"])
                for r in rs:
                    w.writerow([r["ts"], r["node"], r["seq"], r["source"], r["air_t"], r["hum"], r["soil_t"],
                                r["soil_raw"], r["soil_pct"], r["dew_point"], r["vpd"], "; ".join(r["flags"])])
        self.stored += len(rows)

    def broadcast(self, msg: dict):
        if not self.loop:
            return
        txt = json.dumps(msg, default=float)
        for q in list(self.clients):
            self.loop.call_soon_threadsafe(_offer, q, txt)

    def status(self):
        return dict(source=self.source, port=self.port, boot=self.boot, crop=self.crop,
                    rain_24h=self.rain_24h, calibration=self.cal, stored=self.stored + stream_rows_before,
                    readings=len(self.history), anomaly=self.detector.status,
                    alerts=self.notifier.channel_status() if self.notifier else None)


def _offer(q: asyncio.Queue, txt: str):
    if q.full():
        q.get_nowait()
    q.put_nowait(txt)


hub = Hub()
stream_rows_before = 0


# =================================================================== simulator
class Simulator:
    """Plausible field data so the demo runs even without hardware.
    Dashboard buttons trigger events (watering, humid night, heat wave, sensor fault)."""

    def __init__(self):
        self.seq = 0
        self.air_t, self.hum, self.soil_t, self.soil_raw = 27.0, 62.0, 25.5, 640.0
        self.event, self.event_until = None, 0

    def trigger(self, ev: str):
        if ev == "water":
            self.soil_raw = 380 + random.uniform(-15, 15)
            self.soil_t -= 1.5
        elif ev == "dry":
            self.soil_raw = 920
        self.event, self.event_until = ev, time.time() + 60

    def tick(self) -> dict:
        self.seq += 1
        ev = self.event if time.time() < self.event_until else None
        phase = (time.time() % 600) / 600 * 2 * math.pi        # one "day" every 10 minutes
        t_target, h_target = 28 + 4 * math.sin(phase), 60 - 14 * math.sin(phase)
        if ev == "humid":
            t_target, h_target = 19.5, 95
        elif ev == "heat":
            t_target, h_target = 37, 32
        self.air_t += (t_target - self.air_t) * 0.15 + random.gauss(0, 0.15)
        self.hum += (h_target - self.hum) * 0.15 + random.gauss(0, 0.6)
        self.soil_t += ((self.air_t - 2.5) - self.soil_t) * 0.03 + random.gauss(0, 0.05)
        self.soil_raw += 1.2 + (0.8 if self.air_t > 32 else 0) + random.gauss(0, 2)   # soil slowly dries
        self.soil_raw = min(1015, max(300, self.soil_raw))
        r = dict(node="sim-01", seq=self.seq, air_t=round(min(50, self.air_t)), hum=round(min(95, max(20, self.hum))),
                 soil_t=round(self.soil_t * 16) / 16, soil_raw=int(self.soil_raw))
        if ev == "fault" and random.random() < 0.6:
            r["air_t"], r["hum"] = None, None           # DHT11 timeout
            if random.random() < 0.5:
                r["soil_t"] = 85.0                      # loose DS18B20 wire -> garbage
        return r


sim = Simulator()


def find_port():
    if serial is None:
        return None
    for p in list_ports.comports():
        text = f"{p.device} {p.description} {p.manufacturer or ''}".lower()
        if any(h in text for h in ARDUINO_HINTS):
            return p.device
    return None


def acquisition_loop(args):
    """Read the Arduino if present; otherwise run the simulator. Hot-plug aware."""
    next_scan = 0
    while True:
        port = None
        if not args.sim and time.time() >= next_scan:
            port = args.port or find_port()
            next_scan = time.time() + 5
        if port and serial is not None:
            try:
                with serial.Serial(port, args.baud, timeout=5) as ser:
                    hub.port, hub.source = port, "arduino"
                    print(f"[serial] connected to {port} @ {args.baud}")
                    hub.broadcast({"type": "status", "status": hub.status()})
                    while True:
                        line = ser.readline().decode("utf-8", "ignore").strip()
                        if not line:
                            continue
                        try:
                            msg = json.loads(line)
                        except json.JSONDecodeError:
                            print("[serial] skip:", line[:80])
                            continue
                        if msg.get("event") == "boot":
                            hub.boot = msg
                            print("[serial] node booted:", msg)
                            continue
                        try:
                            hub.ingest(msg, "arduino")
                        except Exception as e:  # a bad reading must not drop the serial link
                            print("[ingest] error:", e)
            except Exception as e:  # unplugged, permission denied, port busy ...
                print(f"[serial] {port}: {e}")
                if hub.port and hub.notifier:
                    hub.notifier.raise_alert("device", "critical", "Field node offline",
                                             f"Arduino on {hub.port} disconnected: {e}")
                hub.port = None
                if args.port and not args.fallback:
                    hub.source = "disconnected"
                    hub.broadcast({"type": "status", "status": hub.status()})
                    time.sleep(3)
                    continue
        hub.source = "simulator"
        hub.ingest(sim.tick(), "simulator")
        time.sleep(INTERVAL)


# =================================================================== models
M = {}
SK_LOCK = threading.Lock()


def sk(fn, *args):
    """Run one scikit-learn model call at a time.

    scikit-learn wraps its internal steps in warnings.catch_warnings(), which is not
    thread-safe. When several requests (or a random forest's worker threads) do that at
    once, Python's warning filters can be left empty, and the console then fills with
    "sklearn.utils.parallel.delayed should be used with ..." warnings. Serialising the
    calls, and putting the filter back each time, prevents it.
    """
    with SK_LOCK:
        warnings.filterwarnings("ignore", category=UserWarning)
        return fn(*args)



def load_models():
    for name in ("crop_model", "yield_model", "leaf_model"):
        t0 = time.time()
        try:
            M[name], M[name + "_metrics"] = load_or_train(name)
            print(f"[models] {name} ready ({time.time() - t0:.1f}s)")
        except Exception as e:
            print(f"[models] {name} unavailable: {e}")
    # leaf disease: the YOLO network replaces the SVM when its ONNX file and onnxruntime are available
    try:
        from agrisense import leaf_yolo
        y = leaf_yolo.load()
        M["leaf_svm"], M["leaf_svm_metrics"] = M.get("leaf_model"), M.get("leaf_model_metrics")
        M["leaf_model"], M["leaf_model_metrics"] = y, y.metrics
        print(f"[models] leaf_model: {y.metrics.get('chosen')} ({y.metrics['holdout_accuracy'] * 100:.1f}% on held-out photos)")
    except ImportError:
        print("[models] leaf_model: YOLO needs onnxruntime (pip install onnxruntime); using the SVM for now")
    except Exception as e:
        print(f"[models] leaf_model: YOLO not loaded ({e}); using the SVM")
    if hasattr(M.get("crop_model"), "n_jobs"):
        M["crop_model"].n_jobs = 1          # one row at a time: worker threads only add overhead (and the warning race)
    M["yield_meta"] = json.loads((MODELS / "yield_meta.json").read_text())
    import joblib
    M["yield_hist"] = joblib.load(MODELS / "yield_history.joblib")
    crop_df = pd.read_csv(DATA_RAW / "crop_recommendation.csv")
    M["crop_profile"] = crop_df.groupby("label")[CROP_FEATURES].mean().round(1)
    lf = PROCESSED / "leaf_features.csv"
    if lf.exists():   # average symptom-pixel shares per condition, to explain each diagnosis
        ldf = pd.read_csv(lf, usecols=["label"] + [f"f{i}" for i in range(57, 62)])
        M["leaf_profile"] = {lab: [round(float(v) * 100, 1) for v in g.mean().values] for lab, g in ldf.groupby("label")[[f"f{i}" for i in range(57, 62)]]}
    M["crop_lo"] = crop_df.groupby("label")[CROP_FEATURES].quantile(.1).round(1)    # typical range = middle 80%
    M["crop_hi"] = crop_df.groupby("label")[CROP_FEATURES].quantile(.9).round(1)
    nf = MODELS / "weather_normals.json"
    M["weather_normals"] = json.loads(nf.read_text()) if nf.exists() else {}


# =================================================================== app
SERVE: dict = {}          # host/port the server was started with (for the phone-scanning hint)
@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.loop = asyncio.get_running_loop()
    try:
        added = warehouse.backfill_from_lake(STREAM)
        if added:
            print(f"[warehouse] copied {added} older readings from the data lake into SQLite")
        print(f"[warehouse] {warehouse.count():,} readings stored · daily backup: {warehouse.backup().name}")
    except Exception as e:
        print("[warehouse] backfill/backup skipped:", e)
    gsheets.start_auto_sync()
    g = gsheets.status()
    print(f"[gsheets] {'connected' + (', auto-sync on' if g['auto'] else '') if g['connected'] else 'not connected (History tab > Google Sheets)'}")
    yield
    with hub.lock:
        if hub._buf:
            hub._flush()


app = FastAPI(title="AgriSense", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
(SAMPLES / "leaves").mkdir(parents=True, exist_ok=True)
app.mount("/samples", StaticFiles(directory=SAMPLES), name="samples")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})   # always serve the newest page


@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    q: asyncio.Queue = asyncio.Queue(maxsize=50)
    hub.clients.add(q)
    try:
        with hub.lock:
            hist = list(hub.history)
        # last hour for the chart in compact form; the newest reading in full for the cards
        slim = [{k: r.get(k) for k in ("ts", "air_t", "hum", "soil_t", "soil_pct", "anomaly", "flags")} for r in hist[:-1]]
        await sock.send_text(json.dumps({"type": "snapshot", "history": slim + hist[-1:], "status": hub.status()},
                                        default=float))
        while True:
            await sock.send_text(await q.get())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.clients.discard(q)


@app.get("/api/status")
def status():
    return hub.status()


@app.post("/api/calibrate")
def calibrate(body: dict = Body(...)):
    point = body.get("point")
    if point == "reset":
        hub.cal = {"dry": 1015, "wet": 350}
    elif point in ("dry", "wet"):
        if not hub.latest or hub.latest.get("soil_raw") is None:
            raise HTTPException(400, "No soil reading yet")
        hub.cal[point] = hub.latest["soil_raw"]
    else:
        raise HTTPException(400, "point must be dry, wet or reset")
    CAL_FILE.write_text(json.dumps(hub.cal))
    return hub.cal


@app.post("/api/settings")
def settings(body: dict = Body(...)):
    if "crop" in body and body["crop"]:
        hub.crop = body["crop"]
    if "rain_24h" in body:
        hub.rain_24h = body["rain_24h"]
    if body.get("lat") is not None and body.get("lon") is not None:
        lat, lon = float(body["lat"]), float(body["lon"])
        if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (hub.loc["lat"], hub.loc["lon"]):
            hub.loc = {"lat": round(lat, 4), "lon": round(lon, 4)}
            FIELD_FILE.write_text(json.dumps(hub.loc))
    return hub.status()


# ------------------------------------------------------------ for the n8n Telegram bot
@app.get("/api/bot/status")
def bot_status():
    """Live field status as plain JSON, for the n8n workflow (docs/n8n_agrisense_bot.json)."""
    r = hub.latest
    base = dict(source=hub.source, crop=CROP_NAMES.get(hub.crop, hub.crop.title()), location=hub.loc,
                rain_24h=hub.rain_24h, readings_stored=hub.stored + stream_rows_before)
    if not r:
        return dict(base, ok=False)
    risks = [dict(name=d["name"], level=d["level"], score=d["score"]) for d in r.get("disease_risk") or []
             if d["level"] != "Low"]
    irr = r.get("irrigation") or {}
    return dict(base, ok=True, ts=r["ts"], age_s=round(time.time() - r["t"]),
                air_t=r.get("air_t"), hum=r.get("hum"), soil_t=r.get("soil_t"), soil_pct=r.get("soil_pct"),
                dew_point=r.get("dew_point"), vpd=r.get("vpd"),
                irrigation=dict(action=irr.get("action"), reason=irr.get("reason"), target=irr.get("target")),
                risks=risks, anomaly=bool(r.get("anomaly")), anomaly_reason=r.get("anomaly_reason"),
                flags=[f for f in r.get("flags") or [] if not f.startswith("anomaly")])


BOT_FILE = ROOT / "data" / "bot.json"       # who asked for alerts, and the last alert already sent
BOT_LOCK = threading.Lock()


def _bot_state() -> dict:
    try:
        return {"subscribers": [], "last_alert_id": None, **json.loads(BOT_FILE.read_text())}
    except Exception:
        return {"subscribers": [], "last_alert_id": None}


@app.post("/api/bot/subscribe")
def bot_subscribe(body: dict = Body(...)):
    """/alerts on | off from Telegram: add or remove this chat from the alert list."""
    chat = int(body.get("chat_id"))
    on = str(body.get("on", "true")).lower() not in ("false", "0", "off", "no")
    with BOT_LOCK:
        st = _bot_state()
        subs = [c for c in st["subscribers"] if c != chat] + ([chat] if on else [])
        st["subscribers"] = subs
        BOT_FILE.write_text(json.dumps(st))
    return dict(on=on, subscribers=len(subs))


@app.get("/api/bot/outbox")
def bot_outbox():
    """New alerts for the n8n workflow to send, one message per alert and subscribed chat.
    Each alert is handed out once: the pointer moves on even if nobody is subscribed."""
    with BOT_LOCK:
        st = _bot_state()
        with warehouse.connect() as con:
            top = con.execute("SELECT COALESCE(MAX(id), 0) FROM alerts").fetchone()[0]
            if st["last_alert_id"] is None:                    # first run: don't send old alerts
                rows = []
            else:
                rows = [dict(r) for r in con.execute("SELECT * FROM alerts WHERE id > ? ORDER BY id LIMIT 20",
                                                     (st["last_alert_id"],))]
        if st["last_alert_id"] != top:
            st["last_alert_id"] = top
            BOT_FILE.write_text(json.dumps(st))
    icon = {"critical": "🔴", "warning": "🟠", "info": "🟢"}
    msgs = [dict(chat_id=c, text=f"{icon.get(a['level'], '•')} {a['title']}\n{a['message']}\n🕒 {a['ts'][11:16]}")
            for a in rows for c in st["subscribers"]]
    return dict(messages=msgs)


@app.get("/api/bot/report")
def bot_report():
    """Numbers for the morning report: yesterday, today so far, alerts in the last 24 h and the live status."""
    from datetime import timedelta
    today = datetime.now().date()
    yday = today - timedelta(days=1)
    days = {d["date"]: d for d in warehouse.daily_summary(start=str(yday))}
    since = (datetime.now() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with warehouse.connect() as con:
        alerts = [dict(r) for r in con.execute("SELECT kind, COUNT(*) AS n FROM alerts WHERE ts >= ? "
                                                "GROUP BY kind ORDER BY n DESC", (since,))]
        scans = con.execute("SELECT COUNT(*) FROM leaf_scans WHERE ts >= ?", (since,)).fetchone()[0]
    return dict(date=str(today), yesterday=days.get(str(yday)), today=days.get(str(today)),
                alerts_24h=alerts, leaf_scans_24h=scans, live=bot_status(),
                location=hub.loc, subscribers=_bot_state()["subscribers"])


@app.post("/api/bot/leaf")
async def bot_leaf(file: UploadFile = File(...)):
    """A leaf photo sent to the Telegram bot: diagnosis, treatment, and a picture
    (the photo next to its symptom map) that n8n sends back."""
    import base64
    if "leaf_model" not in M:
        raise HTTPException(503, "Leaf model not loaded")
    try:
        img = Image.open(io.BytesIO(await file.read()))
        img.load()
    except Exception:
        raise HTTPException(400, "Not an image")
    img = _square(img).convert("RGB")
    d = _diagnose(img)
    best, top = d["top"][0], d["top"]
    try:
        warehouse.insert_leaf_scans([_scan_row(d, img, "telegram", file.filename or "telegram.jpg")])
    except Exception as e:
        print("[leaf] could not store scan:", e)
    side = 360                                           # photo | photo with the symptom map
    photo = img.resize((side, side), Image.BILINEAR)
    mapped = photo.copy()
    if d["severity"].get("overlay"):
        over = Image.open(io.BytesIO(base64.b64decode(d["severity"]["overlay"].split(",", 1)[1]))).convert("RGBA")
        mapped.paste(over.resize((side, side), Image.NEAREST), (0, 0), over.resize((side, side), Image.NEAREST))
    pic = Image.new("RGB", (side * 2 + 12, side), (255, 255, 255))
    pic.paste(photo, (0, 0))
    pic.paste(mapped, (side + 12, 0))
    buf = io.BytesIO()
    pic.save(buf, "JPEG", quality=85)
    met = M.get("leaf_model_metrics", {})
    recall = next((c["recall"] for c in met.get("per_class", []) if c["label"] == best["label"]), None)
    sev = d["severity"]
    return dict(label=best["label"], confidence=best["p"],
                second=dict(label=top[1]["label"], p=top[1]["p"]) if len(top) > 1 else None,
                severity=dict(pct=sev["pct"], level=sev["level"], parts=[p for p in sev["parts"] if p["pct"] >= 1]),
                info=LEAF_INFO.get(best["label"], {}), recall=recall, model=met.get("chosen"), ms=d["ms"],
                image_b64=base64.b64encode(buf.getvalue()).decode())


@app.post("/api/sim")
def sim_event(body: dict = Body(...)):
    ev = body.get("event")
    if ev not in ("water", "dry", "humid", "heat", "fault", "normal"):
        raise HTTPException(400, "unknown event")
    if hub.source != "simulator":
        raise HTTPException(409, "Real Arduino connected - interact with the sensors physically!")
    if ev == "normal":
        sim.event_until = 0
    else:
        sim.trigger(ev)
    return {"ok": True, "event": ev}


@app.get("/api/history.csv")
def history_csv():
    with hub.lock:
        hist = list(hub.history)
    buf = io.StringIO()
    cols = ["ts", "source", "air_t", "hum", "soil_t", "soil_raw", "soil_pct", "dew_point", "vpd"]
    pd.DataFrame(hist, columns=cols).to_csv(buf, index=False)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=sensor_readings.csv"})


# ------------------------------------------------------------ warehouse (SQLite)
@app.get("/api/warehouse")
def warehouse_rows(start: str | None = None, end: str | None = None, source: str | None = None,
                   anomalies: bool = False, limit: int = 50, offset: int = 0):
    total, rows = warehouse.query(start, end, source or None, anomalies, min(max(limit, 1), 500), max(offset, 0))
    return dict(total=total, rows=rows)


@app.get("/api/warehouse/stats")
def warehouse_stats(start: str | None = None, end: str | None = None, source: str | None = None):
    return warehouse.stats(start, end, source or None)


@app.get("/api/warehouse.csv")
def warehouse_csv(start: str | None = None, end: str | None = None, source: str | None = None,
                  anomalies: bool = False):
    from fastapi.responses import StreamingResponse

    def gen():
        cols = ["id"] + warehouse.READING_COLS
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for r in warehouse.iter_rows(start, end, source or None, anomalies):
            w.writerow([r[c] for c in cols])
            if buf.tell() > 64_000:
                yield buf.getvalue(); buf.seek(0); buf.truncate()
        yield buf.getvalue()
    name = f"agrisense_readings_{start or 'all'}_{end or 'now'}.csv".replace(":", "")
    return StreamingResponse(gen(), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={name}"})


# ------------------------------------------------------------ alerts
# ------------------------------------------------------------ Google Sheets export
@app.get("/api/gsheets")
def gsheets_status():
    return gsheets.status()


@app.get("/api/gsheets/script")
def gsheets_script():
    return Response(gsheets.script_text(), media_type="text/plain")


@app.post("/api/gsheets/connect")
def gsheets_connect(body: dict = Body(...)):
    try:
        return gsheets.connect(body.get("url", ""))
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/gsheets/disconnect")
def gsheets_disconnect():
    gsheets.disconnect()
    return gsheets.status()


@app.post("/api/gsheets/export")
def gsheets_export(body: dict = Body(default={})):
    try:
        return gsheets.export(body.get("start") or None, body.get("end") or None,
                              body.get("source") or None, bool(body.get("anomalies")))
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/gsheets/auto")
def gsheets_auto(body: dict = Body(...)):
    gsheets.set_auto(bool(body.get("on")))
    return gsheets.status()


@app.get("/api/alerts")
def alerts_list(limit: int = 30):
    return dict(alerts=warehouse.recent_alerts(min(limit, 200)),
                channels=hub.notifier.channel_status() if hub.notifier else None)


@app.post("/api/alerts/telegram")
def telegram_connect(body: dict = Body(...)):
    try:
        ch = hub.notifier.connect_telegram(str(body.get("token") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))
    print(f"[alerts] telegram: connected to @{ch['telegram_bot']} - send /start to it")
    return ch


@app.post("/api/alerts/telegram/disconnect")
def telegram_disconnect():
    try:
        return hub.notifier.disconnect_telegram()
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/alerts/n8n")
def n8n_connect(body: dict = Body(...)):
    try:
        ch = hub.notifier.connect_n8n(str(body.get("url") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))
    print(f"[alerts] n8n: connected to {ch['n8n_url']}")
    return ch


@app.post("/api/alerts/n8n/disconnect")
def n8n_disconnect():
    try:
        return hub.notifier.disconnect_n8n()
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/alerts/n8n/workflow")
def n8n_workflow():
    from agrisense.alerts import N8N_WORKFLOW
    return FileResponse(N8N_WORKFLOW, media_type="application/json", filename="AgriSense_n8n_workflow.json")


@app.post("/api/alerts/test")
def alerts_test():
    a = hub.notifier.raise_alert("test", "info", "Test alert",
                                 "AgriSense alerts are working. You'll get messages like this when the field needs attention.",
                                 force=True)
    return a


# ------------------------------------------------------------ crop advisor
@app.get("/api/crop/meta")
def crop_meta():
    m = M.get("crop_model_metrics", {})
    return dict(ranges=m.get("ranges"), crops=[dict(id=c, name=CROP_NAMES.get(c, c.title()))
                                                 for c in m.get("labels", [])])


@app.post("/api/predict/crop")
def predict_crop(body: dict = Body(...)):
    if "crop_model" not in M:
        raise HTTPException(503, "Crop model not loaded")
    lt = hub.latest or {}
    vals = {
        "N": float(body["N"]), "P": float(body["P"]), "K": float(body["K"]),
        "temperature": float(body.get("temperature") or lt.get("air_t") or 25),
        "humidity": float(body.get("humidity") or lt.get("hum") or 70),
        "ph": float(body["ph"]), "rainfall": float(body["rainfall"]),
    }
    X = pd.DataFrame([vals])[CROP_FEATURES]
    proba = sk(M["crop_model"].predict_proba, X)[0]
    classes = M["crop_model"].classes_
    order = np.argsort(proba)[::-1]
    # "what-if" analysis for every crop: move one condition at a time to that crop's typical value
    # and see how much the model's vote for the crop changes. One batched call, 22 x 7 rows.
    rows = []
    for c in classes:
        for f in CROP_FEATURES:
            v = dict(vals); v[f] = float(M["crop_profile"].loc[c, f]); rows.append(v)
    what_if = sk(M["crop_model"].predict_proba, pd.DataFrame(rows)[CROP_FEATURES]).reshape(len(classes), len(CROP_FEATURES), -1)
    # "soil fit": your N, P, K and pH, with the weather each crop normally grows in (used for rotation,
    # because next season's weather will differ from today's)
    soil_rows = [{**vals, **{f: float(M["crop_profile"].loc[c, f]) for f in ("temperature", "humidity", "rainfall")}} for c in classes]
    soil_fit = sk(M["crop_model"].predict_proba, pd.DataFrame(soil_rows)[CROP_FEATURES])
    allc = []
    for i in order:
        c = classes[i]
        t = dict(id=c, name=CROP_NAMES.get(c, c.title()), p=round(float(proba[i]), 3))
        t["profile"] = M["crop_profile"].loc[c].to_dict()
        t["lo"], t["hi"] = M["crop_lo"].loc[c].to_dict(), M["crop_hi"].loc[c].to_dict()
        t["in_range"] = sum(t["lo"][f] <= vals[f] <= t["hi"][f] for f in CROP_FEATURES)
        t["fertilizer"] = rules.fertilizer_advice(c, vals["N"], vals["P"], vals["K"])
        t["soil_fit"] = round(float(soil_fit[i, i]), 3)
        t["drivers"] = sorted(({"feature": f, "to": t["profile"][f], "gain": round(float(what_if[i, j, i] - proba[i]), 3)}
                               for j, f in enumerate(CROP_FEATURES)), key=lambda d: -d["gain"])
        allc.append(t)
    top = allc[:5]
    best = top[0]
    return dict(input=vals, top=top, all=allc, profile=best["profile"], fertilizer=best["fertilizer"], features=CROP_FEATURES)


# ------------------------------------------------------------ yield
@app.get("/api/yield/options")
def yield_options(state: str | None = None, district: str | None = None, crop: str | None = None):
    meta = M["yield_meta"]
    if not state:
        return sorted(meta)
    if not district:
        return sorted(meta.get(state, {}))
    if not crop:
        return sorted(meta.get(state, {}).get(district, {}))
    seasons = meta.get(state, {}).get(district, {}).get(crop, {})
    return [dict(season=s, mean=v[0], median_area=v[1], n=v[2]) for s, v in seasons.items()]


@app.get("/api/yield/district")
def yield_district(state: str, district: str):
    """Every crop recorded in a district: typical area and average yield (for the 'what this district grows' panel)."""
    out = []
    for crop, seasons in M["yield_meta"].get(state, {}).get(district, {}).items():
        area = sum(v[1] for v in seasons.values())
        best = max(seasons.items(), key=lambda kv: kv[1][1])          # main season = largest area
        out.append(dict(crop=crop, area=area, season=best[0], mean=best[1][0], n=best[1][2]))
    return sorted(out, key=lambda d: -d["area"])


@app.post("/api/predict/yield")
def predict_yield(body: dict = Body(...)):
    state, district, crop, season = body["state"], body["district"], body["crop"], body["season"]
    area = float(body.get("area_ha", 100))
    year = int(body.get("year", 2016))
    hist = M["yield_hist"]
    try:
        series = hist.loc[(district, crop, season)]
    except KeyError:
        series = pd.Series(dtype=float)
    past = series[series.index < year]
    row = {"State_Name": state, "District_Name": district, "Crop": crop, "Season": season,
           "District_Crop": f"{district}|{crop}", "Crop_Year": year, "log_area": math.log1p(area),
           "prev_yield": float(past.iloc[-1]) if len(past) and past.index[-1] >= year - 3 else np.nan,
           "avg3_yield": float(past.iloc[-3:].mean()) if len(past) else np.nan}
    met = M["yield_model_metrics"]
    feats = met.get("features", YIELD_FEATURES)
    normal = M["weather_normals"].get(f"{state}|{season}") if met.get("uses_weather") else None
    rain_pct = float(body.get("rain_pct", 0))       # season rainfall vs normal, %
    temp_delta = float(body.get("temp_delta", 0))   # season temperature vs normal, °C

    def with_weather(rp, td):
        r = dict(row)
        if normal:
            r.update(rain_mm=normal[0] * (1 + rp / 100), temp_c=normal[1] + td, rain_anom_pct=rp, temp_anom=td)
        elif met.get("uses_weather"):
            r.update(rain_mm=np.nan, temp_c=np.nan, rain_anom_pct=np.nan, temp_anom=np.nan)
        return r

    X = pd.DataFrame([with_weather(rain_pct, temp_delta)])[feats]
    pred = float(np.expm1(sk(M["yield_model"].predict, X)[0]))
    weather = None
    if normal:
        steps = [-50, -40, -30, -20, -10, 0, 10, 20, 30, 40, 50]
        Xs = pd.DataFrame([with_weather(p, temp_delta) for p in steps])[feats]
        weather = dict(rain_normal_mm=round(normal[0]), temp_normal_c=round(normal[1], 1),
                       rain_mm=round(normal[0] * (1 + rain_pct / 100)), temp_c=round(normal[1] + temp_delta, 1),
                       rain_pct=rain_pct, temp_delta=temp_delta,
                       sensitivity=[dict(rain_pct=p, yield_t_ha=round(float(v), 3))
                                    for p, v in zip(steps, np.expm1(sk(M["yield_model"].predict, Xs)))])
    mae = met["median_ape_pct"] / 100
    return dict(yield_t_ha=round(pred, 3), production_t=round(pred * area, 1), area_ha=area, year=year,
                band=[round(pred * (1 - mae), 3), round(pred * (1 + mae), 3)],
                history=[dict(year=int(y), yield_t_ha=float(v)) for y, v in series.items()],
                hist_mean=round(float(series.mean()), 3) if len(series) else None,
                uses_weather=bool(met.get("uses_weather")), weather=weather,
                model=dict(r2=met.get("r2"), baseline_r2=met.get("baseline_r2"), mae_t_ha=met.get("mae_t_ha"),
                           median_ape_pct=met.get("median_ape_pct"), split=met.get("split"), n_train=met.get("n_train"),
                           crop=next((c for c in met.get("per_crop", []) if c.get("crop") == crop), None)))


# ------------------------------------------------------------ leaf disease
@app.get("/api/leaf/samples")
def leaf_samples():
    d = SAMPLES / "leaves"
    return sorted(f.name for f in d.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png"))


LEAF_SYMPTOMS = ["green", "yellow", "brown", "dark", "pale"]      # feature columns f57-f61 (see leaf_features.extract)


def _square(img: Image.Image) -> Image.Image:
    w, h = img.size                       # centre-crop to square like PlantVillage photos
    s = min(w, h)
    return img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))


def _thumb(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").resize((120, 120), Image.BILINEAR).save(buf, "JPEG", quality=70)
    return buf.getvalue()


def _diagnose(img: Image.Image, overlay: bool = True) -> dict:
    t0 = time.time()
    feats = extract(img)                  # colour measurements, used for the explanation panel (and by the SVM fallback)
    mdl = M["leaf_model"]
    proba = mdl.predict_proba(img) if hasattr(mdl, "sess") else mdl.predict_proba(feats.reshape(1, -1))[0]
    classes = M["leaf_model"].classes_
    order = np.argsort(proba)[::-1][:3]
    top = [dict(label=classes[i], p=round(float(proba[i]), 3)) for i in order]
    sev = symptom_map(img) if overlay else symptom_map(img, size=128, with_overlay=False)
    return dict(top=top, severity=sev, ms=round((time.time() - t0) * 1000),
                pixels={k: round(float(v) * 100, 1) for k, v in zip(LEAF_SYMPTOMS, feats[57:62])})


def _scan_row(d: dict, img: Image.Image, source: str, name: str) -> dict:
    t = d["top"]
    return dict(ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), source=source, file=name, label=t[0]["label"],
                confidence=t[0]["p"], second_label=t[1]["label"] if len(t) > 1 else None, second_p=t[1]["p"] if len(t) > 1 else None,
                severity_pct=d["severity"]["pct"], severity=d["severity"]["level"], ms=d["ms"], thumb=_thumb(img))


@app.post("/api/predict/leaf")
async def predict_leaf(file: UploadFile = File(...), source: str = Form("upload")):
    if "leaf_model" not in M:
        raise HTTPException(503, "Leaf model not loaded")
    try:
        img = Image.open(io.BytesIO(await file.read()))
        img.load()
    except Exception:
        raise HTTPException(400, "Not an image")
    img = _square(img)
    d = _diagnose(img)
    best = d["top"][0]["label"]
    met = M.get("leaf_model_metrics", {})
    labels = met.get("labels", [])
    recall = next((c["recall"] for c in met.get("per_class", []) if c["label"] == best), None)
    confused = None
    if best in labels and met.get("confusion"):           # which class the model most often mixes this one up with
        row = met["confusion"][labels.index(best)]
        j = max((k for k in range(len(row)) if k != labels.index(best)), key=lambda k: row[k])
        if row[j]:
            confused = dict(label=labels[j], n=row[j], of=sum(row))
    prof = M.get("leaf_profile", {})
    scan_id = None
    try:
        scan_id = warehouse.insert_leaf_scans([_scan_row(d, img, source, file.filename or "photo")])[0]
    except Exception as e:
        print("[leaf] could not store scan:", e)
    return dict(**d, info=LEAF_INFO.get(best, {}), scan_id=scan_id, confused=confused,
                profile=dict(predicted=prof.get(best), healthy=prof.get("Healthy")),
                model=dict(accuracy=met.get("holdout_accuracy"), recall=recall, name=met.get("chosen"), images=met.get("dataset")))


@app.post("/api/predict/leaf/batch")
async def predict_leaf_batch(files: list[UploadFile] = File(...), source: str = Form("survey")):
    """Field survey: diagnose many photos at once, spread over worker threads (the 'map' step of MapReduce),
    then summarise (the 'reduce' step)."""
    if "leaf_model" not in M:
        raise HTTPException(503, "Leaf model not loaded")
    from concurrent.futures import ThreadPoolExecutor
    imgs = []
    for f in files[:200]:
        try:
            im = Image.open(io.BytesIO(await f.read())); im.load(); imgs.append((f.filename or "photo", _square(im)))
        except Exception:
            imgs.append((f.filename or "photo", None))
    workers = max(2, min(8, (os.cpu_count() or 2)))
    t0 = time.time()

    def work(item):
        name, im = item
        if im is None:
            return dict(file=name, error="not an image")
        d = _diagnose(im, overlay=False)
        return dict(file=name, **d, row=_scan_row(d, im, source, name))
    with ThreadPoolExecutor(workers) as pool:
        out = list(pool.map(work, imgs))
    secs = time.time() - t0
    ok = [r for r in out if "error" not in r]
    ids = warehouse.insert_leaf_scans([r.pop("row") for r in ok]) if ok else []
    for r, i in zip(ok, ids):
        r["scan_id"] = i
    counts = {}
    for r in ok:
        counts[r["top"][0]["label"]] = counts.get(r["top"][0]["label"], 0) + 1
    infected = sum(n for k, n in counts.items() if k != "Healthy")
    return dict(results=out, seconds=round(secs, 2), workers=workers, images=len(ok),
                per_second=round(len(ok) / secs, 1) if secs else None, counts=counts,
                infected_pct=round(infected / len(ok) * 100, 1) if ok else 0,
                avg_severity=round(sum(r["severity"]["pct"] for r in ok) / len(ok), 1) if ok else 0)


@app.get("/api/leaf/scans")
def leaf_scans(n: int = 12):
    return warehouse.recent_leaf_scans(min(max(n, 1), 100))


@app.get("/api/leaf/scans/{scan_id}/thumb")
def leaf_scan_thumb(scan_id: int):
    b = warehouse.leaf_thumb(scan_id)
    if not b:
        raise HTTPException(404, "No such scan")
    return Response(b, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/leaf/scans.csv")
def leaf_scans_csv():
    from fastapi.responses import StreamingResponse
    cols = ["id"] + [c for c in warehouse.LEAF_COLS if c != "thumb"]

    def gen():
        buf = io.StringIO(); w = csv.writer(buf); w.writerow(cols)
        for r in warehouse.iter_leaf_scans():
            w.writerow([r[c] for c in cols]); yield buf.getvalue(); buf.seek(0); buf.truncate()
        yield buf.getvalue()
    return StreamingResponse(gen(), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=leaf_scans.csv"})


@app.get("/api/leaf/model")
def leaf_model_info():
    met = M.get("leaf_model_metrics", {})
    return {k: met.get(k) for k in ("labels", "confusion", "per_class", "comparison", "holdout_accuracy", "chosen", "dataset", "features")}


def symptom_map(img: Image.Image, size: int = 256, with_overlay: bool = True) -> dict:
    """Colour each leaf pixel that is not healthy green (yellowing, brown lesions, dark necrosis,
    pale/powdery spots) so the page can overlay it on the photo, and measure how much of the leaf is affected."""
    import base64
    from skimage.color import rgb2hsv
    from agrisense.leaf_features import leaf_mask
    rgb = np.asarray(img.convert("RGB").resize((size, size), Image.BILINEAR), dtype=np.float32) / 255.0
    from scipy.ndimage import binary_erosion, binary_fill_holes
    m = binary_fill_holes(leaf_mask(rgb))
    inner = binary_erosion(m, iterations=5)      # ignore the leaf's outline, where shadows look like dark spots
    hsv = rgb2hsv(rgb)
    hd, sat, val = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    classes = {
        "yellowing": inner & (hd >= 40) & (hd < 70) & (sat > 0.3),
        "brown lesions": inner & (hd >= 10) & (hd < 40) & (val < 0.65),
        "dark necrosis": inner & (val < 0.25),
        "pale spots": inner & (sat < 0.25) & (val > 0.7),
    }
    colours = {"yellowing": (255, 212, 59), "brown lesions": (232, 89, 12), "dark necrosis": (201, 42, 42), "pale spots": (77, 171, 247)}
    over = np.zeros((size, size, 4), dtype=np.uint8)
    leaf_px = max(1, int(m.sum()))
    parts, hit = [], np.zeros_like(m)
    for k, mk in classes.items():
        mk = mk & ~hit                      # each pixel counted once
        hit |= mk
        over[mk] = (*colours[k], 200)
        parts.append(dict(kind=k, pct=round(float(mk.sum()) / leaf_px * 100, 1), color="#%02x%02x%02x" % colours[k]))
    pct = round(float(hit.sum()) / leaf_px * 100, 1)
    overlay_uri = None
    if with_overlay:
        buf = io.BytesIO()
        Image.fromarray(over, "RGBA").save(buf, "PNG", optimize=True)
        overlay_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    level = "none" if pct < 3 else "mild" if pct < 12 else "moderate" if pct < 30 else "severe"
    return dict(pct=pct, level=level, parts=parts, leaf_pct=round(float(m.mean()) * 100, 1),
                overlay=overlay_uri)


@app.get("/api/lan")
def lan_address():
    """The laptop's address on the local Wi-Fi, so a phone can open the dashboard and scan leaves."""
    import socket
    ip = None
    try:
        sck = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sck.connect(("10.255.255.255", 1))      # no packet is sent; this just picks the outgoing interface
        ip = sck.getsockname()[0]
        sck.close()
    except Exception:
        pass
    return dict(ip=ip, port=SERVE.get("port", 8000), open_to_lan=SERVE.get("host") == "0.0.0.0")


# ------------------------------------------------------------ analytics
@app.get("/api/analytics")
def analytics():
    def rd(p):
        return json.loads(p.read_text()) if p.exists() else None
    stream_files = list(STREAM.rglob("*.csv")) if STREAM.exists() else []
    return dict(
        summary=rd(ANALYTICS / "summary.json"), quality=rd(ANALYTICS / "quality_report.json"),
        sources=BIG_DATA_SOURCES,
        models={k: {kk: vv for kk, vv in M.get(k + "_metrics", {}).items() if kk not in ("confusion",)}
                for k in ("crop_model", "yield_model", "leaf_model")},
        stream=dict(files=len(stream_files), mb=round(sum(f.stat().st_size for f in stream_files) / 1e6, 3),
                    rows=hub.stored + stream_rows_before, warehouse_rows=warehouse.count(),
                    warehouse_mb=round(warehouse.DB_PATH.stat().st_size / 1e6, 2) if warehouse.DB_PATH.exists() else 0),
        anomaly=hub.detector.status,
    )


# ------------------------------------------------------------ big data lab
def _bd(fn, *a):
    try:
        return fn(*a)
    except FileNotFoundError:
        raise HTTPException(400, "The data lake is missing. Run: python pipeline/01_ingest_to_lake.py")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.get("/api/bigdata/overview")
def bd_overview():
    parts = bigdata.lake_partitions()
    return dict(bigdata.overview(), crops=bigdata.crop_list(), states=[p["state"] for p in parts],
                partitions=parts, health=bigdata.lake_health(), scale=bigdata.scale_stats())


@app.post("/api/bigdata/mapreduce")
def bd_mapreduce(body: dict = Body(...)):
    crop = str(body.get("crop") or "Rice")
    if crop != "All crops" and crop not in bigdata.crop_list(1000):
        raise HTTPException(400, f"unknown crop: {crop}")
    workers = max(1, min(int(body.get("workers") or 2), 8, os.cpu_count() or 1))
    return _bd(bigdata.run_mapreduce, crop, workers)


@app.get("/api/bigdata/prune")
def bd_prune(state: str = "Karnataka", crop: str = "Rice"):
    return _bd(bigdata.prune_demo, state, crop)


@app.post("/api/bigdata/bench")
def bd_bench():
    return _bd(bigdata.format_bench)


@app.post("/api/bigdata/compact")
def bd_compact():
    return _bd(bigdata.compact_lake)


@app.get("/api/bigdata/scale")
def bd_scale():
    return bigdata.scale_stats()


@app.get("/api/bigdata/sql/schema")
def bd_sql_schema():
    return _bd(bigdata.sql_schema)


@app.post("/api/bigdata/sql")
def bd_sql(body: dict = Body(...)):
    return _bd(bigdata.run_sql, str(body.get("sql") or ""), bool(body.get("explain")))


def main():
    global stream_rows_before
    ap = argparse.ArgumentParser(description="AgriSense live server")
    ap.add_argument("--port", help="serial port, e.g. COM5 or /dev/ttyUSB0 (default: auto-detect)")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--sim", action="store_true", help="use the simulator, ignore hardware")
    ap.add_argument("--fallback", action="store_true", help="with --port: fall back to simulator if port fails")
    ap.add_argument("--http", type=int, default=8000, help="web port (default 8000)")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to open the dashboard from a phone")
    ap.add_argument("--no-browser", action="store_true", help="don't open the dashboard automatically")
    args = ap.parse_args()
    SERVE.update(host=args.host, port=args.http)

    if STREAM.exists():
        for f in STREAM.rglob("*.csv"):
            with f.open() as fh:
                stream_rows_before += max(0, sum(1 for _ in fh) - 1)
    if not any((LAKE / "crop_production").glob("State_Name=*")):
        # first run after cloning: the Parquet lake is generated, not stored in git
        print("Building the data lake from data/raw (first run, about 20 s) ...")
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "pipeline" / "01_ingest_to_lake.py")], cwd=ROOT, check=False)
    print("Loading models ...")
    load_models()
    warehouse.init()
    print(f"[warehouse] {warehouse.DB_PATH.relative_to(ROOT)}: {warehouse.count():,} readings stored")
    if hub.detector.fit(warehouse.recent(3000)):
        print(f"[anomaly] model trained on {hub.detector.trained_on} past readings")
    else:
        print(f"[anomaly] learning: needs {hub.detector.status['min_train']} readings before it starts scoring")
    hub.notifier = Notifier(status_text=hub.telegram_status,
                            on_alert=lambda a: hub.broadcast({"type": "alert", "alert": a,
                                                              "channels": hub.notifier.channel_status()}))
    ch = hub.notifier.channel_status()
    print(f"[alerts] telegram: {'on, ' + str(ch['telegram_chats']) + ' chat(s)' if ch['telegram'] else 'off'}"
          f" | n8n: {'on, ' + ch['n8n_url'] if ch['n8n'] else 'off'}")
    # Telegram commands (/status, /weather) are answered by the n8n workflow in docs/n8n_agrisense_bot.json,
    # so AgriSense does not poll Telegram itself (two pollers on one bot would steal each other's messages).
    threading.Thread(target=acquisition_loop, args=(args,), daemon=True).start()
    print(f"\n  Dashboard:  http://localhost:{args.http}\n")
    if not args.no_browser:
        import webbrowser
        threading.Timer(2.0, webbrowser.open, args=(f"http://localhost:{args.http}",)).start()
    uvicorn.run(app, host=args.host, port=args.http, log_level="warning")


if __name__ == "__main__":
    main()
