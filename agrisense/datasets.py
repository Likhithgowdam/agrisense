"""Public leaf-photo datasets and the ONE way they are split, shared by training (pipeline/05b) and
evaluation (pipeline/06) so a test photo can never end up in training.

PlantVillage  https://github.com/spMohanty/PlantVillage-Dataset   lab photos: one leaf, plain background
PlantDoc      https://github.com/pratikkayal/PlantDoc-Dataset      field/web photos: clutter, mixed light
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from . import PROCESSED

PV_MAP = {"Bacterial_spot": "Bacterial spot", "Early_blight": "Early blight", "Late_blight": "Late blight",
          "Leaf_Mold": "Leaf Mold", "Septoria_leaf_spot": "Septoria leaf spot", "Spider_mites Two-spotted_spider_mite": "Spider mites",
          "Target_Spot": "Target Spot", "Tomato_Yellow_Leaf_Curl_Virus": "Yellow leaf curl virus", "Tomato_mosaic_virus": "Mosaic virus",
          "healthy": "Healthy"}
PD_MAP = {"Tomato Early blight leaf": "Early blight", "Tomato Septoria leaf spot": "Septoria leaf spot", "Tomato leaf": "Healthy",
          "Tomato leaf bacterial spot": "Bacterial spot", "Tomato leaf late blight": "Late blight", "Tomato leaf mosaic virus": "Mosaic virus",
          "Tomato leaf yellow virus": "Yellow leaf curl virus", "Tomato mold leaf": "Leaf Mold", "Tomato two spotted spider mites leaf": "Spider mites"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
SEED = 42


def plantvillage(pv_root: Path) -> dict:
    """lab_train / lab_holdout: the exact 80/20 split the original leaf model used (pipeline/05);
    lab_unseen: PlantVillage photos outside the original 3,199 (never used for training)."""
    d = pd.read_csv(PROCESSED / "leaf_features.csv", usecols=["label", "file"])
    tr, te = train_test_split(np.arange(len(d)), test_size=0.2, stratify=d.label, random_state=42)
    files = {}
    for folder, lab in PV_MAP.items():
        for p in (Path(pv_root) / f"Tomato___{folder}").glob("*"):
            files[p.name] = (p, lab)
    used = set(d.file)
    unseen = {}
    for name, (p, lab) in sorted(files.items()):
        if name not in used:
            unseen.setdefault(lab, []).append(p)
    rnd = random.Random(SEED)
    lab_unseen = [(p, lab) for lab, ps in sorted(unseen.items()) for p in rnd.sample(ps, min(40, len(ps)))]
    return dict(lab_train=[(files[d.file[i]][0], d.label[i]) for i in tr if d.file[i] in files],
                lab_holdout=[(files[d.file[i]][0], d.label[i]) for i in te if d.file[i] in files],
                lab_unseen=lab_unseen)


def plantdoc(pd_root: Path) -> dict:
    """field_train 50 % (fine-tuning), field_cal 15 % (calibration and tuning), field_test 35 % (reported only).
    PlantDoc's own train/test folders are pooled first (its official test split is only ~70 tomato photos)."""
    items = []
    for split in ("train", "test"):
        for folder, lab in PD_MAP.items():
            for p in sorted((Path(pd_root) / split / folder).glob("*")):
                if p.suffix.lower() in IMG_EXT:
                    items.append((p, lab))
    labs = [l for _, l in items]
    counts = pd.Series(labs).value_counts()
    big = [i for i, l in enumerate(labs) if counts[l] >= 10]
    small = [i for i, l in enumerate(labs) if counts[l] < 10]          # e.g. spider mites (2 photos): test only
    tr, rest = train_test_split(big, train_size=0.5, stratify=[labs[i] for i in big], random_state=SEED)
    cal, te = train_test_split(rest, train_size=0.3, stratify=[labs[i] for i in rest], random_state=SEED)
    return dict(field_train=[items[i] for i in tr], field_cal=[items[i] for i in cal], field_test=[items[i] for i in te + small])
