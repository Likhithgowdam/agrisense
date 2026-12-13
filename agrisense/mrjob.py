"""A MapReduce job that the dashboard submits, the way `spark-submit` starts a Spark job.

It runs as its own process, with its own pool of worker processes:

    python -m agrisense.mrjob --crop Rice --workers 4

    MAP      each worker takes one State partition of the Parquet lake and emits
             (year, (production, area)) and (state, (production, area)) pairs.
             A combiner adds up pairs with the same key inside the worker first,
             so far fewer pairs have to be shuffled.
    SHUFFLE  all pairs are grouped by key.
    REDUCE   the values for each key are summed; yield = production / area.

It prints one JSON object: the answer, plus the start and end time of every map
task, so the dashboard can draw which worker ran which partition and when.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from urllib.parse import unquote

import pandas as pd  # noqa: F401  (loaded once per worker at start-up, not inside the first task)
import pyarrow as pa
import pyarrow.parquet as pq

LAKE_PROD = Path(__file__).resolve().parent.parent / "data" / "lake" / "crop_production"
COLS = ["Crop_Year", "Crop", "Area", "Production"]


def partitions() -> list[Path]:
    return sorted(p for p in LAKE_PROD.iterdir() if p.is_dir() and "=" in p.name)


def state_of(part: Path) -> str:
    return unquote(part.name.split("=", 1)[1])


def warm_up():
    """Pool initializer: pay the one-time library set-up in each worker before it takes tasks."""
    pa.table({"x": [1]}).to_pandas()


def mapper(task):
    """MAP + COMBINE for one partition. Runs inside a worker process."""
    path, crop = task
    t0 = time.time()
    part = Path(path)
    files = sorted(f for f in part.glob("*.parquet") if not f.name.startswith(("_", ".")))   # "_" = temporary files
    df = pa.concat_tables([pq.read_table(f, columns=COLS) for f in files]).to_pandas()
    rows = len(df)
    if crop != "All crops":
        df = df[df.Crop == crop]
    else:                                   # skip summary rows such as "Total foodgrain", or they would be counted twice
        df = df[~df.Crop.str.contains("total", case=False, na=False)]
    state = state_of(part)
    pairs = [(("year", int(y)), (float(g.Production.sum()), float(g.Area.sum())))
             for y, g in df.groupby("Crop_Year")]
    if len(df):
        pairs.append((("state", state), (float(df.Production.sum()), float(df.Area.sum()))))
    return dict(state=state, pid=os.getpid(), rows=rows, matched=len(df),
                bytes=sum(f.stat().st_size for f in files),
                emitted=2 * len(df),          # a plain mapper emits one year pair and one state pair per record
                combined=len(pairs), pairs=pairs, t0=t0, t1=time.time())


def run(crop: str, workers: int) -> dict:
    t_start = time.time()
    tasks = [(str(p), crop) for p in partitions()]
    with Pool(workers, initializer=warm_up) as pool:
        results = list(pool.imap_unordered(mapper, tasks, chunksize=1))
    t_map_end = time.time()

    groups = defaultdict(list)                              # SHUFFLE: group by key
    for r in results:
        for k, v in r["pairs"]:
            groups[k].append(v)
    t_shuffle = time.time()

    reduced = {k: (sum(p for p, _ in vs), sum(a for _, a in vs)) for k, vs in groups.items()}   # REDUCE
    t_reduce = time.time()

    by_year = [dict(year=k[1], production_t=round(p), area_ha=round(a), yield_t_ha=round(p / a, 3) if a else None)
               for k, (p, a) in sorted(reduced.items()) if k[0] == "year"]
    by_state = sorted(([k[1], p, a] for k, (p, a) in reduced.items() if k[0] == "state"), key=lambda x: -x[1])
    by_state = [dict(state=s, production_t=round(p), area_ha=round(a), yield_t_ha=round(p / a, 3) if a else None)
                for s, p, a in by_state[:10]]
    first = min(r["t0"] for r in results)
    last = max(r["t1"] for r in results)
    rel = lambda t: round(t - t_start, 4)        # noqa: E731
    return dict(
        crop=crop, workers=workers, cpu=os.cpu_count(), partitions=len(tasks),
        worker_pids=sorted({r["pid"] for r in results}),
        rows=sum(r["rows"] for r in results), matched=sum(r["matched"] for r in results),
        bytes=sum(r["bytes"] for r in results),
        tasks=[dict(state=r["state"], pid=r["pid"], rows=r["rows"], matched=r["matched"], bytes=r["bytes"],
                    emitted=r["emitted"], combined=r["combined"], start=rel(r["t0"]), end=rel(r["t1"]))
               for r in sorted(results, key=lambda r: r["t0"])],
        shuffle=dict(emitted=sum(r["emitted"] for r in results), pairs=sum(r["combined"] for r in results),
                     keys=len(groups)),
        timing=dict(startup=rel(first), map=round(last - first, 4), shuffle=round(t_shuffle - t_map_end, 4),
                    reduce=round(t_reduce - t_shuffle, 4), total=rel(t_reduce)),
        result=dict(by_year=by_year, by_state=by_state),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="AgriSense MapReduce job over the Parquet lake")
    ap.add_argument("--crop", default="Rice")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    a = ap.parse_args()
    print(json.dumps(run(a.crop, max(1, a.workers))))
