"""STEP 5b (optional) - Retrain the leaf model on lab AND real field photos.

The original model (pipeline/05) learned only PlantVillage lab photos: one leaf on a plain background.
On real field photos (PlantDoc) it is right about a quarter of the time. This step trains the same
small network (YOLO11n-cls) on the original lab training split PLUS half of the PlantDoc tomato
photos, repeated 3x so the field photos carry weight. The other PlantDoc photos stay out:
15 % for calibration, 35 % for the test in pipeline/06 (split defined once in agrisense/datasets.py).

Output: models/leaf_yolo_field.onnx + models/leaf_yolo_field_metrics.json
        (pipeline/06 compares it with the original; the app uses whichever --install picks)

Needs:  pip install ultralytics onnx
Run:    python pipeline/05b_finetune_leaf_field.py --plantvillage PATH/raw/color --plantdoc PATH [--epochs 12] [--install]
"""
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import MODELS, ROOT, datasets  # noqa: E402

DS = ROOT / "data" / "processed" / "leaf_field_dataset"
FIELD_REPEAT = 3


def link(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(src.resolve(), dst)
    except OSError:
        shutil.copy2(src, dst)


def build(pv_root, pd_root):
    pv, pdd = datasets.plantvillage(pv_root), datasets.plantdoc(pd_root)
    if DS.exists():
        shutil.rmtree(DS)
    n = 0
    for p, lab in pv["lab_train"]:
        link(p, DS / "train" / lab.replace(" ", "_") / f"lab_{p.name}")
        n += 1
    for k in range(FIELD_REPEAT):
        for i, (p, lab) in enumerate(pdd["field_train"]):
            link(p, DS / "train" / lab.replace(" ", "_") / f"field{k}_{i}{p.suffix.lower()}")
            n += 1
    for p, lab in pv["lab_holdout"]:
        link(p, DS / "val" / lab.replace(" ", "_") / f"lab_{p.name}")
    for i, (p, lab) in enumerate(pdd["field_cal"]):
        link(p, DS / "val" / lab.replace(" ", "_") / f"field_{i}{p.suffix.lower()}")
    return n, len(pv["lab_holdout"]) + len(pdd["field_cal"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plantvillage", required=True, type=Path)
    ap.add_argument("--plantdoc", required=True, type=Path)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--install", action="store_true", help="also make it the model the app uses (old one kept as leaf_yolo_lab.onnx)")
    a = ap.parse_args()
    from ultralytics import YOLO
    n_tr, n_val = build(a.plantvillage, a.plantdoc)
    print(f"training photos {n_tr} (field photos x{FIELD_REPEAT}), validation {n_val}")
    t0 = time.time()
    model = YOLO("yolo11n-cls.pt")
    model.train(data=str(DS), epochs=a.epochs, imgsz=224, batch=32, seed=42, deterministic=True, workers=2,
                project=str(ROOT / "runs"), name="leaf_field", exist_ok=True, plots=False, verbose=False,
                hsv_v=0.5, degrees=15, erasing=0.3)
    best = Path(model.trainer.best)
    onnx = YOLO(str(best)).export(format="onnx", imgsz=224, simplify=True)
    shutil.copy(onnx, MODELS / "leaf_yolo_field.onnx")
    base = json.loads((MODELS / "leaf_yolo_metrics.json").read_text())
    labels = [YOLO(str(best)).names[i].replace("_", " ") for i in range(len(base["labels"]))]
    assert labels == base["labels"], labels
    meta = dict(base, task="Tomato leaf disease (10 classes), lab + field photos",
                dataset=f"PlantVillage lab training split ({n_tr - 3 * 372} photos) + PlantDoc field photos (x{FIELD_REPEAT})",
                epochs=a.epochs, train_seconds=round(time.time() - t0), chosen="YOLO11n-cls (CNN), lab + field")
    for k in ("holdout_accuracy", "per_class", "confusion"):
        meta.pop(k, None)
    meta["note"] = "Accuracy for this model is reported by pipeline/06_evaluate_crop_health.py (models/crop_health_eval.json)."
    (MODELS / "leaf_yolo_field_metrics.json").write_text(json.dumps(meta, indent=1))
    print(f"done in {time.time() - t0:.0f}s -> models/leaf_yolo_field.onnx")
    if a.install:
        if not (MODELS / "leaf_yolo_lab.onnx").exists():
            shutil.copy(MODELS / "leaf_yolo.onnx", MODELS / "leaf_yolo_lab.onnx")
            shutil.copy(MODELS / "leaf_yolo_metrics.json", MODELS / "leaf_yolo_lab_metrics.json")
        shutil.copy(MODELS / "leaf_yolo_field.onnx", MODELS / "leaf_yolo.onnx")
        shutil.copy(MODELS / "leaf_yolo_field_metrics.json", MODELS / "leaf_yolo_metrics.json")
        print("installed as models/leaf_yolo.onnx (previous model kept as leaf_yolo_lab.onnx)")


if __name__ == "__main__":
    main()
