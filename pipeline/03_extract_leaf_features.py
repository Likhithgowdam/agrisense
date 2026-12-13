"""STEP 3 - Turn leaf photos into feature vectors (parallel batch job).

Input : a folder laid out like PlantVillage, one sub-folder per class
            <images_dir>/Tomato___Late_blight/*.jpg
            <images_dir>/Tomato___healthy/*.jpg ...
Output: data/processed/leaf_features.csv  (one row per image)

The shipped CSV was built from a 3,200-image tomato subset of PlantVillage
(github.com/spMohanty/PlantVillage-Dataset). To use more images, download more
of the dataset and run:
    python pipeline/03_extract_leaf_features.py path/to/raw/color
"""
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import PROCESSED  # noqa: E402
from agrisense.leaf_features import extract  # noqa: E402


def pretty(folder: str) -> str:
    name = folder.split("___", 1)[-1].replace("_", " ").strip()
    return {"Spider mites Two-spotted spider mite": "Spider mites",
            "Tomato Yellow Leaf Curl Virus": "Yellow leaf curl virus",
            "Tomato mosaic virus": "Mosaic virus", "healthy": "Healthy"}.get(name, name)


def work(path):
    try:
        return [path.parent.name, path.name, *extract(path)]
    except Exception as e:
        print("skip", path, e)
        return None


if __name__ == "__main__":
    root = Path(sys.argv[1])
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    print(f"{len(files)} images in {len({f.parent for f in files})} classes")
    t0 = time.time()
    with Pool() as pool:
        rows = [r for r in pool.map(work, files, chunksize=32) if r]
    n = len(rows[0]) - 2
    df = pd.DataFrame(rows, columns=["label", "file", *[f"f{i}" for i in range(n)]])
    df["label"] = df["label"].map(pretty)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED / "leaf_features.csv", index=False, float_format="%.5f")
    print(df["label"].value_counts().to_string())
    print(f"done in {time.time() - t0:.1f}s -> {PROCESSED / 'leaf_features.csv'}")
