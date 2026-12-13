"""Export the SQLite warehouse to Google Sheets.

No Google Cloud project or API keys are needed. The user pastes a short Apps Script
(SCRIPT below) into their own Google Sheet and deploys it as a web app; the dashboard
then POSTs rows to that web-app URL. A random token is written into the script so only
this dashboard can add rows.

Saved in data/gsheets.json: web-app URL, token, auto-sync flag, last synced row id.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import urllib.error
import urllib.request

from . import ROOT, warehouse

CONFIG = ROOT / "data" / "gsheets.json"
CHUNK = 2000            # rows per request (Apps Script handles this comfortably)
HEADER = ["id"] + warehouse.READING_COLS
SYNC_SHEET = "Live sync"

SCRIPT = r"""// AgriSense -> Google Sheets bridge. Paste into Extensions > Apps Script, then Deploy > New deployment > Web app.
const TOKEN = '__TOKEN__';

function doPost(e) {
  const body = JSON.parse(e.postData.contents);
  if (body.token !== TOKEN) return out({ok: false, error: 'wrong token'});
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(body.sheet) || ss.insertSheet(body.sheet);
  if (body.reset) {
    sh.clearContents();
    sh.getRange(1, 1, 1, body.header.length).setValues([body.header]).setFontWeight('bold');
    sh.setFrozenRows(1);
  } else if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, body.header.length).setValues([body.header]).setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  if (body.rows && body.rows.length) {
    sh.getRange(sh.getLastRow() + 1, 1, body.rows.length, body.rows[0].length).setValues(body.rows);
  }
  return out({ok: true, rows: Math.max(0, sh.getLastRow() - 1), url: ss.getUrl()});
}

function doGet() {
  return out({ok: true, app: 'agrisense', url: SpreadsheetApp.getActiveSpreadsheet().getUrl()});
}

function out(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
"""

_lock = threading.Lock()
state = {"busy": False, "last_result": None, "last_error": None, "last_sync": None}


def load() -> dict:
    try:
        c = json.loads(CONFIG.read_text())
    except Exception:
        c = {}
    if not c.get("token"):
        c["token"] = secrets.token_urlsafe(18)
        save(c)
    return c


def save(c: dict):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(c, indent=2))


def script_text() -> str:
    return SCRIPT.replace("__TOKEN__", load()["token"])


def _call(url: str, payload: dict | None = None, timeout=60) -> dict:
    """POST (or GET when payload is None). Apps Script answers with a 302 to the result,
    which urllib follows as a GET, so the JSON we read is doPost's return value."""
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Google answered HTTP {e.code}. Check the web app is deployed with access 'Anyone'.")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Could not reach Google ({e.reason}). Is the internet on?")
    try:
        res = json.loads(text)
    except ValueError:
        raise RuntimeError("Google returned a web page instead of data. Redeploy the script as a Web app "
                           "with 'Execute as: Me' and 'Who has access: Anyone', then paste the new URL.")
    if not res.get("ok"):
        raise RuntimeError(res.get("error") or "the sheet rejected the request")
    return res


def status() -> dict:
    c = load()
    return {"connected": bool(c.get("url")), "sheet_url": c.get("sheet_url"), "auto": bool(c.get("auto")),
            "last_id": c.get("last_id", 0), **{k: v for k, v in state.items()}}


def connect(url: str) -> dict:
    url = (url or "").strip()
    if not url.startswith("https://script.google.com/"):
        raise RuntimeError("That isn't an Apps Script web-app URL. It should start with https://script.google.com/macros/s/")
    res = _call(url)                                            # doGet: proves the deployment is reachable
    _call(url, {"token": load()["token"], "sheet": "Readings", "header": HEADER, "rows": []})   # proves the token matches
    c = load(); c.update(url=url, sheet_url=res.get("url")); save(c)
    return status()


def disconnect():
    c = load(); c.pop("url", None); c.pop("sheet_url", None); c["auto"] = False; save(c)


def _row(r: dict) -> list:
    return ["" if r.get(k) is None else r[k] for k in HEADER]


def export(start=None, end=None, source=None, anomalies=False) -> dict:
    """Replace the 'Readings' sheet with the chosen range and refresh 'Daily summary'."""
    c = load()
    if not c.get("url"):
        raise RuntimeError("Connect a Google Sheet first.")
    with _lock:
        state["busy"] = True
        try:
            sent, buf, first = 0, [], True
            for r in warehouse.iter_rows(start, end, source, anomalies):
                buf.append(_row(r))
                if len(buf) >= CHUNK:
                    _call(c["url"], {"token": c["token"], "sheet": "Readings", "header": HEADER, "rows": buf, "reset": first})
                    sent += len(buf); buf, first = [], False
            res = _call(c["url"], {"token": c["token"], "sheet": "Readings", "header": HEADER, "rows": buf, "reset": first})
            sent += len(buf)
            daily = warehouse.daily_summary(start, end, source)
            if daily:
                _call(c["url"], {"token": c["token"], "sheet": "Daily summary", "header": list(daily[0].keys()),
                                 "rows": [["" if v is None else v for v in d.values()] for d in daily], "reset": True})
            out = {"rows": sent, "days": len(daily), "sheet_url": res.get("url") or c.get("sheet_url")}
            state.update(last_result=out, last_error=None, last_sync=time.strftime("%Y-%m-%d %H:%M:%S"))
            return out
        except Exception as e:
            state["last_error"] = str(e)
            raise
        finally:
            state["busy"] = False


def set_auto(on: bool):
    """Auto-sync keeps its own tab, "Live sync", so it never mixes with a filtered export.
    The first run copies every stored reading, then only new ones are appended."""
    c = load(); c["auto"] = bool(on); save(c)


def sync_new() -> int:
    """Append readings newer than the last synced id. Used by the auto-sync loop."""
    c = load()
    if not (c.get("url") and c.get("auto")) or state["busy"]:
        return 0
    with _lock:
        rows = warehouse.rows_after(c.get("last_id", 0), limit=CHUNK)
        if not rows:
            return 0
        try:
            res = _call(c["url"], {"token": c["token"], "sheet": SYNC_SHEET, "header": HEADER, "rows": [_row(r) for r in rows]})
        except Exception as e:
            state["last_error"] = str(e)
            return 0
        c = load(); c["last_id"] = rows[-1]["id"]; c["sheet_url"] = res.get("url") or c.get("sheet_url"); save(c)
        state.update(last_error=None, last_sync=time.strftime("%Y-%m-%d %H:%M:%S"))
        return len(rows)


def start_auto_sync(every=60):
    def loop():
        while True:
            time.sleep(every)
            try:
                while sync_new() >= CHUNK:     # catch up quickly after a long gap
                    pass
            except Exception as e:
                state["last_error"] = str(e)
    threading.Thread(target=loop, daemon=True, name="gsheets-sync").start()
