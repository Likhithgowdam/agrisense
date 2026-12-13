"""AgriSense - a data pipeline and machine learning for everyday farm decisions."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw"
LAKE = ROOT / "data" / "lake"
PROCESSED = ROOT / "data" / "processed"
ANALYTICS = ROOT / "data" / "analytics"
MODELS = ROOT / "models"
SAMPLES = ROOT / "samples"

for _p in (LAKE, PROCESSED, ANALYTICS, MODELS):
    _p.mkdir(parents=True, exist_ok=True)
