"""Big data lab: the live demonstrations behind the dashboard's Big data tab.

  overview()        sizes and row counts of every store (lake, stream, warehouse, images)
  run_mapreduce()   submits agrisense/mrjob.py as a separate job process with N workers
  prune_demo()      the same query with and without partition pruning
  format_bench()    raw CSV against the Parquet lake: size, full read, 2-column read
  compact_lake()    rewrites each partition as one file with one row group (the
                    "small files" fix that Hive, Spark and Delta Lake call compaction)
  scale_stats()     measured bytes per reading and live rate, for the scale calculator
  sql_schema() / run_sql()
                    a read-only SQL console over the crop lake (loaded into an in-memory
                    SQLite table) and the sensor warehouse (attached read-only)
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

import pyarrow.dataset as ds
import pyarrow.parquet as pq

from . import ANALYTICS, DATA_RAW, LAKE, ROOT, warehouse

PROD = LAKE / "crop_production"
STREAM = LAKE / "sensor_stream"
RAW_CSV = DATA_RAW / "crop_production_india.csv"
LEAVES = DATA_RAW / "leaves"
COMPACTION = ANALYTICS / "compaction.json"
_cache: dict = {}
_job_lock = threading.Lock()
_lake_lock = threading.Lock()          # nothing reads the lake while it is being compacted


def _data_files(part: Path) -> list[Path]:
    # pyarrow skips files starting with "_" or "."; so do we (temporary compaction files)
    return sorted(f for f in part.glob("*.parquet") if not f.name.startswith(("_", ".")))


def _best(fn, n=3):
    """Run fn n times, return (fastest seconds, last result). The first run warms the disk cache."""
    best, out = None, None
    for _ in range(n):
        t = time.perf_counter()
        out = fn()
        dt = time.perf_counter() - t
        best = dt if best is None else min(best, dt)
    return best, out


# ------------------------------------------------------------------ overview
def _part_dirs() -> list[Path]:
    return sorted(p for p in PROD.iterdir() if p.is_dir() and "=" in p.name) if PROD.exists() else []


def lake_partitions() -> list[dict]:
    files = [f for p in _part_dirs() for f in _data_files(p)]
    key = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
    if _cache.get("parts", (None,))[0] != key:
        parts = []
        for p in _part_dirs():
            fs = _data_files(p)
            mds = [pq.ParquetFile(f).metadata for f in fs]
            parts.append(dict(state=unquote(p.name.split("=", 1)[1]), files=len(fs),
                              bytes=sum(f.stat().st_size for f in fs), rows=sum(m.num_rows for m in mds),
                              row_groups=sum(m.num_row_groups for m in mds)))
        _cache["parts"] = (key, parts)
    return _cache["parts"][1]


def lake_health() -> dict:
    parts = lake_partitions()
    rec = json.loads(COMPACTION.read_text()) if COMPACTION.exists() else None
    n_rg = sum(p["row_groups"] for p in parts)
    rows = sum(p["rows"] for p in parts)
    return dict(partitions=len(parts), files=sum(p["files"] for p in parts), row_groups=n_rg,
                rows_per_group=round(rows / n_rg) if n_rg else 0, bytes=sum(p["bytes"] for p in parts),
                compact=n_rg <= len(parts), last=rec)


def crop_list(n=24) -> list[str]:
    if not _part_dirs():
        return []
    if "crops" not in _cache:
        t = ds.dataset(PROD, format="parquet", partitioning="hive").to_table(columns=["Crop", "Area"]).to_pandas()
        _cache["crops"] = [c for c in t.groupby("Crop").Area.sum().sort_values(ascending=False).index
                           if "total" not in c.lower()]       # "Total foodgrain" etc. are summary rows
    return _cache["crops"][:n]


def _leaf_images() -> int:
    if "leaves" not in _cache:
        _cache["leaves"] = sum(1 for p in LEAVES.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")) \
            if LEAVES.exists() else 0
    return _cache["leaves"]


def _stream_files():
    return sorted(STREAM.rglob("*.csv")) if STREAM.exists() else []


def overview() -> dict:
    parts = lake_partitions()
    files = _stream_files()
    with warehouse.connect() as con:
        n = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sensor_readings", "alerts", "leaf_scans")}
        n["anomalies"] = con.execute("SELECT COALESCE(SUM(anomaly), 0) FROM sensor_readings").fetchone()[0]
    db = warehouse.DB_PATH
    db_bytes = sum(f.stat().st_size for f in (db, Path(str(db) + "-wal")) if f.exists())
    backups = sorted((db.parent.parent / "backups").glob("*.db")) if (db.parent.parent / "backups").exists() else []
    return dict(
        raw_csv=dict(bytes=RAW_CSV.stat().st_size if RAW_CSV.exists() else 0),
        lake=dict(partitions=len(parts), files=sum(p["files"] for p in parts), rows=sum(p["rows"] for p in parts),
                  bytes=sum(p["bytes"] for p in parts)),
        stream=dict(days=len(files), bytes=sum(f.stat().st_size for f in files)),
        warehouse=dict(readings=n["sensor_readings"], alerts=n["alerts"], leaf_scans=n["leaf_scans"],
                       anomalies=n["anomalies"], bytes=db_bytes, backups=len(backups)),
        images=dict(leaves=_leaf_images()),
        cpu=os.cpu_count() or 1,
    )


# ------------------------------------------------------------------ MapReduce
def run_mapreduce(crop: str, workers: int) -> dict:
    if not _job_lock.acquire(blocking=False):
        raise RuntimeError("A MapReduce job is already running. Wait for it to finish.")
    try:
        with _lake_lock:
            env = dict(os.environ, PYTHONPATH=str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""))
            t0 = time.time()
            p = subprocess.run([sys.executable, "-m", "agrisense.mrjob", "--crop", crop, "--workers", str(workers)],
                               cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=300,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            wall = time.time() - t0
        if p.returncode:
            err = (p.stderr or "").strip().splitlines()
            raise RuntimeError(err[-1] if err else "the job process failed")
        out = json.loads(p.stdout.strip().splitlines()[-1])
        out["timing"]["submit"] = round(max(0.0, wall - out["timing"]["total"]), 3)
        out["timing"]["wall"] = round(wall, 3)
        return out
    finally:
        _job_lock.release()


# ------------------------------------------------------------------ storage demos
def _dataset():
    return ds.dataset(PROD, format="parquet", partitioning="hive")


def prune_demo(state: str, crop: str) -> dict:
    cols = ["State_Name", "Crop_Year", "Crop", "Area", "Production"]
    flt = (ds.field("State_Name") == state) & (ds.field("Crop") == crop)
    with _lake_lock:
        parts = {p["state"]: p for p in lake_partitions()}
        if state not in parts:
            raise ValueError(f"unknown state: {state}")
        dset = _dataset()

        def full():                      # no partitions used: read every file, then filter in memory
            t = dset.to_table(columns=cols)
            df = t.to_pandas()
            return t.num_rows, df[(df.State_Name == state) & (df.Crop == crop)]

        def pruned():                    # the filter on the partition column skips every other folder
            t = dset.to_table(columns=cols, filter=flt)
            return t.num_rows, t.to_pandas()

        t_full, (scanned, a) = _best(full)
        t_pruned, (_, b) = _best(pruned)
        read = [unquote(Path(f.path).parent.name.split("=", 1)[1]) for f in dset.get_fragments(filter=flt)]
    g = b.groupby("Crop_Year").agg(p=("Production", "sum"), a=("Area", "sum")).reset_index()
    return dict(
        state=state, crop=crop, partitions=len(parts),
        full=dict(seconds=round(t_full, 4), partitions_read=len(parts), bytes=sum(p["bytes"] for p in parts.values()),
                  rows_scanned=scanned, matched=len(a)),
        pruned=dict(seconds=round(t_pruned, 4), partitions_read=len(read), bytes=sum(parts[s]["bytes"] for s in read),
                    rows_scanned=sum(parts[s]["rows"] for s in read), matched=len(b), read=read),
        answer=[dict(year=int(r.Crop_Year), area_ha=round(r.a), yield_t_ha=round(r.p / r.a, 3) if r.a else None)
                for r in g.itertuples()],
    )


def _parquet_reads(dset, n=3):
    two = ["Crop", "Production"]
    t_all, df = _best(lambda: dset.to_table().to_pandas(), n)
    t_two, _ = _best(lambda: dset.to_table(columns=two).to_pandas(), n)
    return t_all, t_two, df


def format_bench() -> dict:
    import pandas as pd
    two = ["Crop", "Production"]
    with _lake_lock:
        dset = _dataset()
        two_bytes = 0                 # what Parquet reads for two columns: only those column chunks
        for f in dset.files:
            md = pq.ParquetFile(f).metadata
            names = [md.schema.column(i).name for i in range(md.num_columns)]
            for rg in range(md.num_row_groups):
                two_bytes += sum(md.row_group(rg).column(names.index(c)).total_compressed_size for c in two if c in names)
        t_pq_all, t_pq_two, pq_df = _parquet_reads(dset)
        lake_bytes = sum(p["bytes"] for p in lake_partitions())
    t_csv_all, csv_df = _best(lambda: pd.read_csv(RAW_CSV), 2)
    t_csv_two, _ = _best(lambda: pd.read_csv(RAW_CSV, usecols=two), 2)
    return dict(
        csv=dict(bytes=RAW_CSV.stat().st_size, rows=len(csv_df), cols=csv_df.shape[1],
                 all_s=round(t_csv_all, 4), two_s=round(t_csv_two, 4), two_bytes=RAW_CSV.stat().st_size),
        parquet=dict(bytes=lake_bytes, rows=len(pq_df), cols=pq_df.shape[1],
                     all_s=round(t_pq_all, 4), two_s=round(t_pq_two, 4), two_bytes=two_bytes),
        health=lake_health(),
    )


def compact_lake() -> dict:
    """Rewrite every partition as ONE file with ONE row group.

    The first lake was written in many tiny row groups (about 350 rows each). Every row
    group costs a separate metadata lookup and read, so reads were slow. This is the
    "small files problem"; Hive, Spark and Delta Lake fix it the same way (compaction).
    The swap is safe: the new file is written under a name pyarrow ignores, its row count
    is checked, and only then does it replace the old file.
    """
    import pyarrow as pa
    with _lake_lock:
        before_h = lake_health()
        if before_h["compact"]:
            return dict(changed=False, health=before_h)
        b_all, b_two, _ = _parquet_reads(_dataset())
        done, failed = 0, []
        for part in _part_dirs():
            files = _data_files(part)
            if len(files) == 1 and pq.ParquetFile(files[0]).metadata.num_row_groups == 1:
                continue
            table = pa.concat_tables([pq.read_table(f) for f in files]).combine_chunks()
            tmp = part / "_compacting.tmp"
            pq.write_table(table, tmp, row_group_size=max(1, table.num_rows), compression="snappy")
            if pq.ParquetFile(tmp).metadata.num_rows != table.num_rows:
                tmp.unlink(missing_ok=True)
                failed.append(part.name)
                continue
            moved = []
            try:
                for f in files[1:]:                       # hide extra files first (pyarrow skips "_" names)
                    hidden = f.with_name("_old_" + f.name)
                    os.replace(f, hidden)
                    moved.append((hidden, f))
                os.replace(tmp, files[0])                 # atomic swap: old file -> compacted file
            except OSError:
                for hidden, f in moved:                   # put everything back as it was
                    os.replace(hidden, f)
                tmp.unlink(missing_ok=True)
                failed.append(part.name)
                continue
            for hidden, _ in moved:
                try:
                    hidden.unlink()
                except OSError:
                    pass                                  # ignored by readers anyway
            done += 1
        after_h = lake_health()
        a_all, a_two, _ = _parquet_reads(_dataset())
    rec = dict(ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), partitions_rewritten=done, failed=failed,
               before=dict(files=before_h["files"], row_groups=before_h["row_groups"], bytes=before_h["bytes"],
                           read_all_s=round(b_all, 4), read_two_s=round(b_two, 4)),
               after=dict(files=after_h["files"], row_groups=after_h["row_groups"], bytes=after_h["bytes"],
                          read_all_s=round(a_all, 4), read_two_s=round(a_two, 4)))
    COMPACTION.write_text(json.dumps(rec, indent=2))
    qr = ANALYTICS / "quality_report.json"           # keep the reported lake size in step
    if qr.exists():
        q = json.loads(qr.read_text())
        q.setdefault("production", {})["lake_mb"] = round(after_h["bytes"] / 1e6, 2)
        for d in q.get("lake", []):
            if d.get("dataset") == "crop_production":
                d.update(files=after_h["files"], mb=round(after_h["bytes"] / 1e6, 2))
        qr.write_text(json.dumps(q, indent=2))
    return dict(changed=True, record=rec, health=lake_health())


def scale_stats() -> dict:
    files = _stream_files()
    rows = 0
    for f in files:
        with f.open("rb") as fh:
            rows += max(0, sum(1 for _ in fh) - 1)
    stream_bytes = sum(f.stat().st_size for f in files)
    n = warehouse.count()
    db = warehouse.DB_PATH
    db_bytes = sum(f.stat().st_size for f in (db, Path(str(db) + "-wal")) if f.exists())
    since = (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    with warehouse.connect() as con:
        last10 = con.execute("SELECT COUNT(*) FROM sensor_readings WHERE ts >= ?", (since,)).fetchone()[0]
    return dict(stream_rows=rows, stream_bytes=stream_bytes,
                csv_bytes_per_row=round(stream_bytes / rows, 1) if rows else 80.0,
                warehouse_rows=n, warehouse_bytes=db_bytes,
                db_bytes_per_row=round(db_bytes / n, 1) if n else 140.0,
                per_minute_now=round(last10 / 10, 1))


# ------------------------------------------------------------------ SQL console
_sql = dict(con=None, tables=None, lock=threading.Lock(), built_s=None)
_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}


def _authorize(action, *_):
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def _sql_con():
    """In-memory SQLite: the crop lake as table `crops`, the sensor warehouse attached read-only."""
    if _sql["con"] is not None:
        return _sql["con"]
    if not _part_dirs():
        raise FileNotFoundError("the crop data lake is missing")
    t0 = time.perf_counter()
    con = sqlite3.connect("file:agrisense_lab?mode=memory", uri=True, check_same_thread=False)
    df = ds.dataset(PROD, format="parquet", partitioning="hive").to_table().to_pandas()
    df = df.rename(columns={"State_Name": "state", "District_Name": "district", "Crop_Year": "year", "Season": "season",
                            "Crop": "crop", "Area": "area_ha", "Production": "production_t", "Yield_t_ha": "yield_t_ha"})
    df = df[["state", "district", "year", "season", "crop", "area_ha", "production_t", "yield_t_ha"]]
    df["state"] = df["state"].astype(str)
    con.execute("CREATE TABLE crops (state TEXT, district TEXT, year INTEGER, season TEXT, crop TEXT, "
                "area_ha REAL, production_t REAL, yield_t_ha REAL)")
    con.executemany("INSERT INTO crops VALUES (?,?,?,?,?,?,?,?)", df.itertuples(index=False, name=None))
    con.execute("CREATE INDEX idx_crops_crop ON crops(crop)")
    con.execute("CREATE INDEX idx_crops_state ON crops(state, district)")
    con.commit()
    tables = [("crops", "main", "Crop production from the Parquet lake (cleaned, 1997-2015)")]
    try:
        con.execute("ATTACH DATABASE ? AS warehouse", (warehouse.DB_PATH.resolve().as_uri() + "?mode=ro",))
        tables += [("sensor_readings", "warehouse", "Every sensor reading from the field node"),
                   ("alerts", "warehouse", "Every alert raised and where it was sent"),
                   ("leaf_scans", "warehouse", "Every leaf photo checked by the YOLO model")]
    except sqlite3.Error as e:
        print("[sql] warehouse not attached:", e)
    meta = []
    for name, db, about in tables:
        cols = [dict(name=r[1], type=r[2] or "") for r in con.execute(f"PRAGMA {db}.table_info({name})")]
        if cols:
            meta.append(dict(name=name, db=db, about=about, columns=cols))
    con.set_authorizer(_authorize)          # from now on: reading only
    _sql.update(con=con, tables=meta, built_s=round(time.perf_counter() - t0, 2))
    return con


def sql_schema() -> dict:
    with _sql["lock"]:
        con = _sql_con()
        out = []
        for t in _sql["tables"]:
            try:
                n = con.execute(f"SELECT COUNT(*) FROM {t['db']}.{t['name']}").fetchone()[0]
            except sqlite3.Error:
                n = None
            out.append(dict(t, rows=n))
    return dict(tables=out, built_s=_sql["built_s"])


def _cell(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"[binary, {len(bytes(v)) / 1024:.1f} kB]"
    if isinstance(v, float):
        return round(v, 4)
    return v


def run_sql(q: str, explain: bool = False, limit: int = 500) -> dict:
    q = (q or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", q):
        raise ValueError("This console is read-only: start the query with SELECT or WITH.")
    if ";" in re.sub(r"'[^']*'", "", q):
        raise ValueError("Run one query at a time (remove the extra semicolon).")
    with _sql["lock"]:
        con = _sql_con()
        deadline = time.time() + 10
        con.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 20000)
        try:
            t = time.perf_counter()
            cur = con.execute(("EXPLAIN QUERY PLAN " if explain else "") + q)
            rows = cur.fetchmany(limit + 1)
            ms = (time.perf_counter() - t) * 1000
            cols = [d[0] for d in cur.description or []]
        except sqlite3.OperationalError as e:
            msg = str(e)
            if "interrupted" in msg:
                msg = "The query took longer than 10 seconds and was stopped."
            elif "not authorized" in msg:
                msg = "Not allowed here: this console can only read data."
            raise ValueError(msg)
        finally:
            con.set_progress_handler(None, 0)
    if explain:
        return dict(plan=[r[-1] for r in rows], ms=round(ms, 2))
    return dict(columns=cols, rows=[[_cell(v) for v in r] for r in rows[:limit]],
                truncated=len(rows) > limit, ms=round(ms, 2))
