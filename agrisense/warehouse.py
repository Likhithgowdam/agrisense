"""SQLite data warehouse for the live sensor stream and alerts.

Every reading from the Arduino (or simulator) is written here as well as to
the Parquet/CSV data lake, so the dashboard can query any date range with SQL
and the anomaly model can train on past data after a restart.

Tables
  sensor_readings  one row per reading (raw values, derived values, anomaly score)
  alerts           every alert raised, and which channels it was sent to
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

from . import ROOT

DB_PATH = ROOT / "data" / "warehouse" / "agrisense.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()

READING_COLS = ["ts", "node", "source", "seq", "air_t", "hum", "soil_t", "soil_raw", "soil_pct",
                "dew_point", "vpd", "anomaly", "anomaly_score", "flags"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS sensor_readings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,          -- local time, 'YYYY-MM-DD HH:MM:SS'
    node          TEXT,
    source        TEXT,                   -- 'arduino' or 'simulator'
    seq           INTEGER,
    air_t         REAL,                   -- DHT11 °C   (NULL = sensor fault)
    hum           REAL,                   -- DHT11 %RH
    soil_t        REAL,                   -- DS18B20 °C
    soil_raw      INTEGER,                -- ADC 0-1023
    soil_pct      REAL,                   -- calibrated moisture %
    dew_point     REAL,
    vpd           REAL,
    anomaly       INTEGER DEFAULT 0,      -- 1 = flagged by Isolation Forest
    anomaly_score REAL,
    flags         TEXT                    -- rule-based quality flags
);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON sensor_readings(ts);

CREATE TABLE IF NOT EXISTS alerts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    kind      TEXT,                       -- irrigation / disease / anomaly / device / test
    level     TEXT,                       -- critical / warning / info
    title     TEXT,
    message   TEXT,
    channels  TEXT                        -- where it was delivered, e.g. 'telegram, n8n'
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);

CREATE TABLE IF NOT EXISTS leaf_scans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    source       TEXT,                    -- upload / camera / sample / survey
    file         TEXT,
    label        TEXT,                    -- predicted condition
    confidence   REAL,
    second_label TEXT,
    second_p     REAL,
    severity_pct REAL,                    -- % of leaf area showing symptoms
    severity     TEXT,                    -- none / mild / moderate / severe
    ms           INTEGER,
    thumb        BLOB                     -- 120 px JPEG for the scan log
);
CREATE INDEX IF NOT EXISTS idx_leaf_ts ON leaf_scans(ts);
"""


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with _lock, connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)


# ------------------------------------------------------------------ readings
def insert_readings(rows: list[dict]):
    if not rows:
        return
    vals = [(r["ts"], r.get("node"), r.get("source"), r.get("seq"), r.get("air_t"), r.get("hum"),
             r.get("soil_t"), r.get("soil_raw"), r.get("soil_pct"), r.get("dew_point"), r.get("vpd"),
             int(bool(r.get("anomaly"))), r.get("anomaly_score"), "; ".join(r.get("flags") or []))
            for r in rows]
    with _lock, connect() as con:
        con.executemany(f"INSERT INTO sensor_readings ({', '.join(READING_COLS)}) "
                        f"VALUES ({', '.join('?' * len(READING_COLS))})", vals)


def _where(start=None, end=None, source=None, anomalies_only=False):
    sql, args = [], []
    if start and start.startswith("now-") and start.endswith("h"):   # e.g. "now-1h", measured on the server's clock
        from datetime import datetime, timedelta
        start = (datetime.now() - timedelta(hours=float(start[4:-1]))).strftime("%Y-%m-%d %H:%M:%S")
    if start:
        sql.append("ts >= ?"); args.append(start)
    if end:
        sql.append("ts <= ?"); args.append(end if len(end) > 10 else end + " 23:59:59")
    if source:
        sql.append("source = ?"); args.append(source)
    if anomalies_only:
        sql.append("anomaly = 1")
    return (" WHERE " + " AND ".join(sql)) if sql else "", args


def query(start=None, end=None, source=None, anomalies_only=False, limit=100, offset=0):
    w, args = _where(start, end, source, anomalies_only)
    with connect() as con:
        total = con.execute(f"SELECT COUNT(*) FROM sensor_readings{w}", args).fetchone()[0]
        rows = con.execute(f"SELECT id, {', '.join(READING_COLS)} FROM sensor_readings{w} "
                           f"ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
    return total, [dict(r) for r in rows]


def iter_rows(start=None, end=None, source=None, anomalies_only=False):
    w, args = _where(start, end, source, anomalies_only)
    with connect() as con:
        for r in con.execute(f"SELECT id, {', '.join(READING_COLS)} FROM sensor_readings{w} "
                             f"ORDER BY ts", args):
            yield dict(r)


def stats(start=None, end=None, source=None):
    w, args = _where(start, end, source)
    with connect() as con:
        s = dict(con.execute(f"""
            SELECT COUNT(*) AS readings, MIN(ts) AS first, MAX(ts) AS last,
                   ROUND(AVG(air_t),1) AS avg_air_t, ROUND(MIN(air_t),1) AS min_air_t, ROUND(MAX(air_t),1) AS max_air_t,
                   ROUND(AVG(hum),1) AS avg_hum, ROUND(MIN(hum),1) AS min_hum, ROUND(MAX(hum),1) AS max_hum,
                   ROUND(AVG(soil_t),1) AS avg_soil_t, ROUND(MIN(soil_t),1) AS min_soil_t, ROUND(MAX(soil_t),1) AS max_soil_t,
                   ROUND(AVG(soil_pct),1) AS avg_soil_pct, ROUND(MIN(soil_pct),1) AS min_soil_pct, ROUND(MAX(soil_pct),1) AS max_soil_pct,
                   SUM(CASE WHEN air_t IS NULL OR hum IS NULL OR soil_t IS NULL THEN 1 ELSE 0 END) AS missing,
                   SUM(anomaly) AS anomalies,
                   SUM(CASE WHEN source='arduino' THEN 1 ELSE 0 END) AS from_arduino
            FROM sensor_readings{w}""", args).fetchone())
        # time buckets: per minute for a few hours of data, hourly up to 2 days, then daily
        span_days = 0
        if s["first"] and s["last"]:
            span_days = con.execute("SELECT julianday(?) - julianday(?)", (s["last"], s["first"])).fetchone()[0]
        if span_days <= 3 / 24:
            name, bucket = "minute", "substr(ts,1,16)"
        elif span_days <= 10:
            name, bucket = "hour", "substr(ts,1,13)||':00'"
        else:
            name, bucket = "day", "substr(ts,1,10)"
        series = [dict(r) for r in con.execute(f"""
            SELECT {bucket} AS bucket, COUNT(*) AS n,
                   ROUND(AVG(air_t),2) AS air_t, ROUND(AVG(hum),2) AS hum,
                   ROUND(AVG(soil_t),2) AS soil_t, ROUND(AVG(soil_pct),2) AS soil_pct,
                   MIN(air_t) AS air_t_min, MAX(air_t) AS air_t_max, MIN(hum) AS hum_min, MAX(hum) AS hum_max,
                   MIN(soil_t) AS soil_t_min, MAX(soil_t) AS soil_t_max, MIN(soil_pct) AS soil_pct_min, MAX(soil_pct) AS soil_pct_max,
                   SUM(anomaly) AS anomalies
            FROM sensor_readings{w} GROUP BY bucket ORDER BY bucket""", args)]
        # day x hour-of-day averages for the heatmap (kept to about six weeks so the grid stays readable)
        heat = []
        if span_days <= 45:
            heat = [dict(r) for r in con.execute(f"""
                SELECT substr(ts,1,10) AS day, CAST(substr(ts,12,2) AS INTEGER) AS hour, COUNT(*) AS n,
                       ROUND(AVG(air_t),1) AS air_t, ROUND(AVG(hum),1) AS hum,
                       ROUND(AVG(soil_t),1) AS soil_t, ROUND(AVG(soil_pct),1) AS soil_pct
                FROM sensor_readings{w}{" AND" if w else " WHERE"} anomaly = 0      -- glitches would distort the pattern
                GROUP BY day, hour ORDER BY day, hour""", args)]
    s["bucket"] = name
    s["series"] = series
    s["heat"] = heat
    return s


def rows_after(last_id: int, limit=2000):
    with connect() as con:
        rows = con.execute(f"SELECT id, {', '.join(READING_COLS)} FROM sensor_readings WHERE id > ? "
                           f"ORDER BY id LIMIT ?", (last_id, limit)).fetchall()
    return [dict(r) for r in rows]


def daily_summary(start=None, end=None, source=None):
    w, args = _where(start, end, source)
    with connect() as con:
        rows = con.execute(f"""
            SELECT substr(ts,1,10) AS date, COUNT(*) AS readings,
                   ROUND(AVG(air_t),1) AS air_avg_c, ROUND(MIN(air_t),1) AS air_min_c, ROUND(MAX(air_t),1) AS air_max_c,
                   ROUND(AVG(hum),1) AS humidity_avg_pct,
                   ROUND(AVG(soil_pct),1) AS soil_moisture_avg_pct, ROUND(MIN(soil_pct),1) AS soil_moisture_min_pct,
                   ROUND(AVG(soil_t),1) AS soil_temp_avg_c,
                   SUM(anomaly) AS anomalies,
                   SUM(CASE WHEN air_t IS NULL OR hum IS NULL OR soil_t IS NULL THEN 1 ELSE 0 END) AS missing,
                   SUM(CASE WHEN source='arduino' THEN 1 ELSE 0 END) AS from_arduino
            FROM sensor_readings{w} GROUP BY date ORDER BY date""", args).fetchall()
    return [dict(r) for r in rows]


def backfill_from_lake(stream_dir) -> int:
    """Copy any reading that is in the CSV data lake but not yet in SQLite (for example
    readings saved before the warehouse existed). Safe to run every start: matches on
    timestamp + node, so nothing is added twice."""
    import csv
    from pathlib import Path
    num = {"air_t", "hum", "soil_t", "soil_pct", "dew_point", "vpd"}
    added = 0
    for f in sorted(Path(stream_dir).glob("date=*/readings.csv")):
        day = f.parent.name[5:]
        with connect() as con:
            have = {(r[0], r[1]) for r in con.execute(
                "SELECT ts, node FROM sensor_readings WHERE ts BETWEEN ? AND ?", (day, day + " 23:59:59"))}
        rows = []
        with f.open(newline="") as fh:
            for r in csv.DictReader(fh):
                if not r.get("ts") or (r["ts"], r.get("node") or None) in have:
                    continue
                row = {k: (None if v in ("", None) else v) for k, v in r.items()}
                for k in num:
                    row[k] = float(row[k]) if row.get(k) is not None else None
                for k in ("seq", "soil_raw"):
                    row[k] = int(float(row[k])) if row.get(k) is not None else None
                row["flags"] = [x for x in (row.get("flags") or "").split("; ") if x]
                rows.append(row)
                have.add((r["ts"], row.get("node")))
        if rows:
            insert_readings(rows)
            added += len(rows)
    return added


def backup(keep: int = 30):
    """Once a day, copy the warehouse to data/backups/agrisense-YYYY-MM-DD.db using
    SQLite's online backup (safe while the server is writing). Keeps the last `keep` copies."""
    from datetime import date
    bdir = DB_PATH.parent.parent / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    dest = bdir / f"agrisense-{date.today().isoformat()}.db"
    if not dest.exists():
        src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close(); src.close()
    old = sorted(bdir.glob("agrisense-*.db"))[:-keep]
    for f in old:
        f.unlink()
    return dest


def recent(n=2000):
    with connect() as con:
        rows = con.execute(f"SELECT {', '.join(READING_COLS)} FROM sensor_readings "
                           f"ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [dict(r) for r in reversed(rows)]


def hourly_means(hours: int = 72, source: str | None = None):
    """Hourly average air temperature and humidity for the last `hours` (for disease-weather rules offline)."""
    from datetime import datetime, timedelta
    since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    with connect() as con:
        rows = con.execute("SELECT substr(ts,1,13) h, AVG(air_t) t, AVG(hum) rh FROM sensor_readings "
                           "WHERE ts>=? AND air_t IS NOT NULL AND hum IS NOT NULL" + (" AND source=?" if source else "") +
                           " GROUP BY h ORDER BY h", (since, source) if source else (since,)).fetchall()
    return [dict(time=r["h"] + ":00", t=r["t"], rh=r["rh"], rain=0.0) for r in rows]


def count():
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM sensor_readings").fetchone()[0]


# ------------------------------------------------------------------ alerts
def insert_alert(a: dict) -> int:
    with _lock, connect() as con:
        cur = con.execute("INSERT INTO alerts (ts, kind, level, title, message, channels) VALUES (?,?,?,?,?,?)",
                          (a["ts"], a["kind"], a["level"], a["title"], a["message"], a.get("channels", "")))
        return cur.lastrowid


def update_alert_channels(alert_id: int, channels: str):
    with _lock, connect() as con:
        con.execute("UPDATE alerts SET channels=? WHERE id=?", (channels, alert_id))


# ------------------------------------------------------------------ leaf scans
LEAF_COLS = ["ts", "source", "file", "label", "confidence", "second_label", "second_p", "severity_pct", "severity", "ms", "thumb"]


def insert_leaf_scans(rows: list[dict]) -> list[int]:
    ids = []
    with _lock, connect() as con:
        for r in rows:
            cur = con.execute(f"INSERT INTO leaf_scans ({', '.join(LEAF_COLS)}) VALUES ({', '.join('?' * len(LEAF_COLS))})",
                              [r.get(c) for c in LEAF_COLS])
            ids.append(cur.lastrowid)
    return ids


def recent_leaf_scans(n=12):
    with connect() as con:
        rows = con.execute(f"SELECT id, {', '.join(c for c in LEAF_COLS if c != 'thumb')} FROM leaf_scans "
                           f"ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        total = con.execute("SELECT COUNT(*) FROM leaf_scans").fetchone()[0]
        by_label = [dict(r) for r in con.execute(
            "SELECT label, COUNT(*) AS n, ROUND(AVG(severity_pct),1) AS avg_sev FROM leaf_scans GROUP BY label ORDER BY n DESC")]
    return dict(total=total, scans=[dict(r) for r in rows], by_label=by_label)


def leaf_thumb(scan_id: int):
    with connect() as con:
        r = con.execute("SELECT thumb FROM leaf_scans WHERE id = ?", (scan_id,)).fetchone()
    return r[0] if r else None


def iter_leaf_scans():
    with connect() as con:
        for r in con.execute(f"SELECT id, {', '.join(c for c in LEAF_COLS if c != 'thumb')} FROM leaf_scans ORDER BY id"):
            yield dict(r)


def recent_alerts(n=50):
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (n,))]
