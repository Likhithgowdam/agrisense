"""Rebuild everything from the raw data: data lake -> MapReduce analytics -> ML models.

    python build_all.py

(Trained models are already included, so you only need this to show the
pipeline running live, or after changing the data.)
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def step(title, cmd):
    print(f"\n=== {title} ===")
    t0 = time.time()
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"--- done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    step("1. Ingest raw data into the partitioned data lake", ["pipeline/01_ingest_to_lake.py"])
    step("2. MapReduce analytics", ["pipeline/02_mapreduce_analytics.py"])
    from agrisense import models
    print("\n=== 3. Train crop classifier (6 algorithms compared) ===")
    models.train_crop()
    print("\n=== 4. Train yield regressor (train 1997-2011, test 2012-2015) ===")
    models.train_yield()
    print("\n=== 5. Train leaf-disease classifier ===")
    models.train_leaf()
    print("\nAll done. Start the dashboard with:  python server/app.py")
