"""STEP 2 - Distributed-style analytics on the data lake (MapReduce pattern).

Each Parquet partition (one per State) is handed to a separate worker process
- exactly what Hadoop MapReduce / Spark do across machines:

    MAP     : worker reads ONE partition and emits (key, (production, area))
    SHUFFLE : results are grouped by key
    REDUCE  : sums are combined into the final answer

The same job is also written for Apache Spark in spark_job.py.

Run:  python pipeline/02_mapreduce_analytics.py
"""
import json
import os
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import ANALYTICS, LAKE  # noqa: E402

PROD = LAKE / "crop_production"


# ------------------------------------------------------------------ MapReduce
def mapper(partition_dir: str):
    """MAP: one State partition -> list of (key, (production, area)) pairs."""
    df = pd.read_parquet(partition_dir)
    state = Path(partition_dir).name.split("=", 1)[1].replace("%20", " ")
    pairs = []
    for (crop, year), g in df.groupby(["Crop", "Crop_Year"]):
        pairs.append((("crop_year", crop, int(year)), (g.Production.sum(), g.Area.sum())))
    for crop, g in df.groupby("Crop"):
        pairs.append((("state_crop", state, crop), (g.Production.sum(), g.Area.sum())))
    for season, g in df.groupby("Season"):
        pairs.append((("season", season), (g.Production.sum(), g.Area.sum())))
    return os.getpid(), len(df), pairs


def shuffle(mapped):
    groups = defaultdict(list)
    for _, _, pairs in mapped:
        for k, v in pairs:
            groups[k].append(v)
    return groups


def reducer(groups):
    return {k: (sum(p for p, _ in vs), sum(a for _, a in vs)) for k, vs in groups.items()}


def run_mapreduce(workers: int):
    parts = sorted(str(p) for p in PROD.iterdir() if p.is_dir())
    t0 = time.time()
    with Pool(workers) as pool:
        mapped = pool.map(mapper, parts)
    t_map = time.time() - t0
    groups = shuffle(mapped)
    reduced = reducer(groups)
    return reduced, dict(partitions=len(parts), workers=workers,
                         worker_pids=len({pid for pid, _, _ in mapped}),
                         rows=sum(n for _, n, _ in mapped),
                         intermediate_pairs=sum(len(p) for _, _, p in mapped),
                         map_seconds=round(t_map, 2), total_seconds=round(time.time() - t0, 2))


# ------------------------------------------------------------------ analytics
def build_summary(reduced, mr_stats):
    crop_tot = defaultdict(lambda: [0.0, 0.0])
    year_crop = defaultdict(dict)
    for k, (p, a) in reduced.items():
        if k[0] == "crop_year":
            _, crop, year = k
            crop_tot[crop][0] += p
            crop_tot[crop][1] += a
            year_crop[crop][year] = (p, a)

    top = sorted(crop_tot.items(), key=lambda kv: -kv[1][1])[:10]
    top_crops_area = [dict(crop=c, area_mha=round(a / 1e6, 2), production_mt=round(p / 1e6, 2),
                           yield_t_ha=round(p / a, 2)) for c, (p, a) in top]

    trend = {}
    for crop in ("Rice", "Wheat", "Maize", "Groundnut", "Jowar"):
        ys = sorted(year_crop.get(crop, {}).items())
        trend[crop] = [dict(year=y, yield_t_ha=round(p / a, 3)) for y, (p, a) in ys if a > 0 and 1998 <= y <= 2014]

    seasons = sorted(((k[1], a) for k, (p, a) in reduced.items() if k[0] == "season"), key=lambda x: -x[1])
    season_area = [dict(season=s, area_mha=round(a / 1e6, 2)) for s, a in seasons]

    rice_states = sorted(((k[1], p / a) for k, (p, a) in reduced.items()
                          if k[0] == "state_crop" and k[2] == "Rice" and a > 50_000), key=lambda x: -x[1])
    rice_state_yield = [dict(state=s, yield_t_ha=round(y, 2)) for s, y in rice_states[:12]]

    # Predicate push-down: read ONLY the Karnataka partition from the lake
    dset = ds.dataset(str(PROD), format="parquet", partitioning="hive")
    ka = dset.to_table(filter=ds.field("State_Name") == "Karnataka").to_pandas()
    ka_crops = (ka.groupby("Crop").agg(area=("Area", "sum"), prod=("Production", "sum"))
                .sort_values("area", ascending=False).head(10))
    ka_top_crops = [dict(crop=c, area_kha=round(r.area / 1e3, 1), yield_t_ha=round(r["prod"] / r.area, 2))
                    for c, r in ka_crops.iterrows()]
    ka_dist = (ka[ka.Crop.isin(["Rice", "Maize", "Jowar", "Ragi", "Groundnut", "Sunflower", "Arhar/Tur"])]
               .groupby("District_Name").agg(area=("Area", "sum"), prod=("Production", "sum"))
               .sort_values("area", ascending=False).head(12))
    ka_districts = [dict(district=d, area_kha=round(r.area / 1e3, 1)) for d, r in ka_dist.iterrows()]

    full = dset.to_table(columns=["District_Name", "Crop", "Crop_Year"]).to_pandas()
    totals = dict(records=mr_stats["rows"], states=mr_stats["partitions"],
                  districts=int(full.District_Name.nunique()), crops=int(full.Crop.nunique()),
                  years=f"{int(full.Crop_Year.min())}-{int(full.Crop_Year.max())}")
    return dict(totals=totals, mapreduce=mr_stats, top_crops_area=top_crops_area, yield_trend=trend,
                season_area=season_area, rice_state_yield=rice_state_yield,
                karnataka=dict(rows=len(ka), top_crops=ka_top_crops, districts=ka_districts))


if __name__ == "__main__":
    workers = min(4, os.cpu_count() or 2)
    print(f"Running MapReduce over {PROD} with {workers} worker processes ...")
    reduced, stats = run_mapreduce(workers)
    print(json.dumps(stats, indent=2))
    summary = build_summary(reduced, stats)
    (ANALYTICS / "summary.json").write_text(json.dumps(summary, indent=2))
    print("Top crops by cultivated area:")
    for r in summary["top_crops_area"][:5]:
        print(f"  {r['crop']:<12} {r['area_mha']:>7} M ha   {r['yield_t_ha']} t/ha")
    print(f"\nWrote {ANALYTICS / 'summary.json'}")
