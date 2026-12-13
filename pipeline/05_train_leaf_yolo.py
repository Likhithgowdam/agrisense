"""STEP 5 (optional) - Train the YOLO leaf-disease classifier and export it to ONNX.

Fine-tunes Ultralytics YOLO11n-cls (a small convolutional network pre-trained on
ImageNet) on the 3,199 PlantVillage tomato photos in data/raw/leaves, using the
SAME 80/20 split as the earlier SVM, so the two accuracies are comparable.

Output: models/leaf_yolo.onnx and models/leaf_yolo_metrics.json, which the
dashboard loads with onnxruntime (no PyTorch needed at run time).

Needs:  pip install ultralytics onnx       (PyTorch comes with it; a GPU is optional)
Run:    python pipeline/05_train_leaf_yolo.py            (about 30 min on a laptop CPU)
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import MODELS, PROCESSED, ROOT  # noqa: E402

RAW = ROOT / "data" / "raw" / "leaves"
DS = ROOT / "data" / "processed" / "leaf_yolo_dataset"
EPOCHS, IMGSZ = 15, 224


def build_split():
    """train/ and val/ folders (one sub-folder per class), split exactly like the SVM."""
    d = pd.read_csv(PROCESSED / "leaf_features.csv", usecols=["label", "file"])
    tr, te = train_test_split(np.arange(len(d)), test_size=0.2, stratify=d.label, random_state=42)
    where = {p.name: p for p in RAW.rglob("*") if p.is_file()}
    if DS.exists():
        shutil.rmtree(DS)
    for split, ids in (("train", tr), ("val", te)):
        for i in ids:
            dst = DS / split / d.label[i].replace(" ", "_")
            dst.mkdir(parents=True, exist_ok=True)
            src = where[d.file[i]]
            try:
                os.link(src, dst / src.name)
            except OSError:
                shutil.copy2(src, dst / src.name)
    return len(tr), len(te)


def evaluate(model, labels):
    y_true, y_pred = [], []
    for k, lab in enumerate(labels):
        for p in sorted((DS / "val" / lab.replace(" ", "_")).iterdir()):
            r = model.predict(str(p), imgsz=IMGSZ, verbose=False)[0]
            y_true.append(k); y_pred.append(int(r.probs.top1))
    cm = confusion_matrix(y_true, y_pred, labels=range(len(labels)))
    acc = float(np.trace(cm) / cm.sum())
    per = [dict(label=l, n=int(cm[i].sum()), recall=round(float(cm[i, i] / cm[i].sum()), 3)) for i, l in enumerate(labels)]
    return acc, per, cm.tolist()


if __name__ == "__main__":
    from ultralytics import YOLO
    n_tr, n_te = build_split()
    print(f"split: {n_tr} training photos, {n_te} test photos")
    t0 = time.time()
    model = YOLO("yolo11n-cls.pt")
    model.train(data=str(DS), epochs=EPOCHS, imgsz=IMGSZ, batch=32, seed=42, deterministic=True,
                plots=False, project=str(ROOT / "runs"), name="leaf_yolo", exist_ok=True)
    train_s = time.time() - t0
    best = YOLO(str(model.trainer.best))     # weights from the epoch with the best accuracy
    labels = [best.names[i].replace("_", " ") for i in range(len(best.names))]
    acc, per, cm = evaluate(best, labels)
    onnx = Path(best.export(format="onnx", imgsz=IMGSZ, simplify=True, dynamic=False))
    shutil.copy2(onnx, MODELS / "leaf_yolo.onnx")
    svm = json.loads((MODELS / "leaf_model_metrics.json").read_text())
    metrics = dict(
        task="Tomato leaf disease detection (image classification, 10 classes)",
        dataset=f"PlantVillage tomato subset - {n_tr + n_te:,} leaf images",
        features=f"Raw {IMGSZ}x{IMGSZ} photo; the network learns its own features",
        chosen="YOLO11n-cls (CNN)", imgsz=IMGSZ, epochs=EPOCHS, train_seconds=round(train_s),
        holdout_accuracy=round(acc, 4), labels=labels, per_class=per, confusion=cm,
        comparison=[dict(model="YOLO11n-cls (CNN)", accuracy=round(acc, 4))] + svm.get("comparison", []),
    )
    (MODELS / "leaf_yolo_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"YOLO accuracy on {n_te} test photos: {acc * 100:.1f}%  (SVM was {svm['holdout_accuracy'] * 100:.1f}%)")
