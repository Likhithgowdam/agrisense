"""YOLO leaf-disease classifier (Ultralytics YOLO11n-cls, exported to ONNX).

The model was fine-tuned on the same 3,199 PlantVillage tomato photos as the
earlier SVM, with the same 80/20 split, by pipeline/05_train_leaf_yolo.py.
At run time it only needs `onnxruntime` (no PyTorch), so it runs on any laptop.

Files:  models/leaf_yolo.onnx          the network
        models/leaf_yolo_metrics.json  labels, accuracy, confusion matrix
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image

from . import MODELS

ONNX = MODELS / "leaf_yolo.onnx"
METRICS = MODELS / "leaf_yolo_metrics.json"


class YoloLeaf:
    def __init__(self, onnx=None, metrics=None):
        import onnxruntime as ort                      # ImportError -> caller falls back to the SVM
        self.metrics = json.loads((metrics or METRICS).read_text())
        self.labels = self.metrics["labels"]            # same order as the network's outputs
        self.sess = ort.InferenceSession(str(onnx or ONNX), providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.size = int(self.metrics.get("imgsz", 224))
        self.classes_ = np.array(self.labels)

    def _prep(self, img: Image.Image) -> np.ndarray:
        # same as Ultralytics' classify transform: shortest side -> size, centre crop, RGB 0-1, CHW
        img = img.convert("RGB")
        w, h = img.size
        s = self.size / min(w, h)
        img = img.resize((max(self.size, round(w * s)), max(self.size, round(h * s))), Image.BILINEAR)
        w, h = img.size
        l, t = (w - self.size) // 2, (h - self.size) // 2
        img = img.crop((l, t, l + self.size, t + self.size))
        x = np.asarray(img, dtype=np.float32) / 255.0
        return x.transpose(2, 0, 1)[None]

    def predict_proba(self, img: Image.Image) -> np.ndarray:
        p = self.sess.run(None, {self.inp: self._prep(img)})[0][0].astype(np.float64)
        if p.min() < 0 or abs(p.sum() - 1) > 1e-3:      # logits -> probabilities, just in case
            p = np.exp(p - p.max()); p /= p.sum()
        return p


def load(onnx=None, metrics=None):
    onnx, metrics = onnx or ONNX, metrics or METRICS
    if not (onnx.exists() and metrics.exists()):
        raise FileNotFoundError(f"{onnx.name} not found")
    return YoloLeaf(onnx, metrics)
