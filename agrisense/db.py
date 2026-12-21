"""Database for the field book and sign-in: MongoDB Atlas online, a local JSON file offline.

MONGODB_URI set   -> pymongo against that cluster (database name from the link, else "agrisense")
MONGODB_URI unset -> mongomock in memory, saved to data/warehouse/agrisense_db.json after every write,
                     so the laptop keeps working with no internet and no database server.
AGRISENSE_DB_FILE overrides the offline file (the tests point it at a temporary folder).

setup() runs once per database, not once per server: a lock document stops two servers that start
together from both creating the admin or both importing the old SQLite field book, and a "setup"
document lets every later start skip the work.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import ROOT

SETUP_VERSION = 1
LOCK_SECONDS = 60

_client = None
_db = None
_mode = None
_save_lock = threading.Lock()


def offline_file() -> Path:
    return Path(os.environ.get("AGRISENSE_DB_FILE") or ROOT / "data" / "warehouse" / "agrisense_db.json")


def mode() -> str:
    get()
    return _mode


def get():
    """The database handle (created on first use)."""
    global _client, _db, _mode
    if _db is not None:
        return _db
    uri = os.environ.get("MONGODB_URI", "").strip()
    if uri:
        import pymongo
        _client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=8000, appname="agrisense")
        try:
            name = _client.get_default_database().name
        except Exception:
            name = "agrisense"
        _db, _mode = _client[name], "mongodb"
    else:
        import mongomock
        _client = mongomock.MongoClient()
        _db, _mode = _client["agrisense"], "offline"
        _load_offline()
    return _db


def reset():
    """Forget the handle (tests switch files between runs)."""
    global _client, _db, _mode
    _client = _db = _mode = None


# ------------------------------------------------------------------ offline file
def _enc(v):
    if isinstance(v, (bytes, bytearray)):
        return {"$b64": base64.b64encode(bytes(v)).decode()}
    if isinstance(v, datetime):
        return {"$dt": v.isoformat()}
    if isinstance(v, dict):
        return {k: _enc(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_enc(x) for x in v]
    return v


def _dec(v):
    if isinstance(v, dict):
        if set(v) == {"$b64"}:
            return base64.b64decode(v["$b64"])
        if set(v) == {"$dt"}:
            return datetime.fromisoformat(v["$dt"])
        return {k: _dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def _load_offline():
    f = offline_file()
    if not f.exists():
        return
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:                         # a damaged file must not stop the server
        print(f"[db] could not read {f.name} ({e}); starting with an empty offline database")
        return
    for name, docs in data.items():
        if docs:
            _db[name].insert_many([_dec(d) for d in docs])


_batch = threading.local()


class batch:
    """with db.batch(): many writes, one save of the offline file at the end."""
    def __enter__(self):
        _batch.depth = getattr(_batch, "depth", 0) + 1

    def __exit__(self, *exc):
        _batch.depth -= 1
        if _batch.depth == 0:
            saved()


def saved():
    """Call after a write. Offline: write every collection to the JSON file (atomically). Online: nothing."""
    if _mode != "offline" or getattr(_batch, "depth", 0):
        return
    with _save_lock:
        f = offline_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        out = {n: [_enc(d) for d in _db[n].find({})] for n in _db.list_collection_names()}
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, f)


# ------------------------------------------------------------------ ids
def next_id(name: str) -> int:
    """Whole-number ids, as the app has always used (atomic, safe with several servers)."""
    from pymongo import ReturnDocument
    d = get()["counters"].find_one_and_update({"_id": name}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return int(d["n"])


def bump_counter(name: str, at_least: int):
    get()["counters"].update_one({"_id": name, "n": {"$lt": at_least}}, {"$set": {"n": at_least}})
    get()["counters"].update_one({"_id": name}, {"$setOnInsert": {"n": at_least}}, upsert=True)


# ------------------------------------------------------------------ first start
def is_set_up() -> bool:
    d = get()["meta"].find_one({"_id": "setup"})
    return bool(d and d.get("version", 0) >= SETUP_VERSION)


def _take_lock(owner: str) -> bool:
    from pymongo.errors import DuplicateKeyError
    meta, now = get()["meta"], time.time()
    try:
        meta.insert_one({"_id": "setup_lock", "owner": owner, "until": now + LOCK_SECONDS})
        return True
    except DuplicateKeyError:
        # a lock left by a server that crashed mid-setup expires, and the next server takes it over
        r = meta.update_one({"_id": "setup_lock", "until": {"$lt": now}}, {"$set": {"owner": owner, "until": now + LOCK_SECONDS}})
        return r.modified_count == 1


def setup(steps, wait_s: float = 45.0) -> str:
    """Run `steps(db)` once for this database. Returns 'ready' (fast path), 'done' (this server ran it)
    or 'waited' (another server ran it while this one waited)."""
    if is_set_up():
        return "ready"
    owner = secrets.token_hex(6)
    deadline = time.time() + wait_s
    while not _take_lock(owner):
        if is_set_up():
            return "waited"
        if time.time() > deadline:
            raise RuntimeError("database setup is locked by another server; try again in a minute")
        time.sleep(0.25)
    try:
        if is_set_up():                            # finished between our check and taking the lock
            return "waited"
        steps(get())
        get()["meta"].update_one({"_id": "setup"}, {"$set": {"version": SETUP_VERSION, "at": datetime.now(timezone.utc).isoformat()}}, upsert=True)
        saved()
        return "done"
    finally:
        get()["meta"].delete_one({"_id": "setup_lock", "owner": owner})
        saved()


def count() -> int:
    """Records in the field book (plots + checks), for /api/health."""
    d = get()
    return d["plots"].count_documents({}) + d["reports"].count_documents({})
