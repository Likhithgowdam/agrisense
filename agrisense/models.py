"""Training + loading of the three ML models.

  crop_model   : classification  - which crop suits this soil & weather (22 crops)
  yield_model  : regression      - tonnes/hectare for a district, crop, season
  leaf_model   : classification  - tomato leaf disease from a photo (10 classes)

Each trainer writes a .joblib model plus a JSON with its evaluation metrics.
If a saved model can't be loaded (e.g. different scikit-learn version) the
server simply retrains it from the data in this folder.
"""
from __future__ import annotations

import json
import time
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingRegressor, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, mean_absolute_error, r2_score)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline, Pipeline
from sklearn.preprocessing import OrdinalEncoder, StandardScaler, TargetEncoder
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

from . import DATA_RAW, LAKE, MODELS, PROCESSED

warnings.filterwarnings("ignore", category=UserWarning)

CROP_FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]


def _save(name, model, metrics):
    import sklearn
    metrics["sklearn_version"] = sklearn.__version__
    joblib.dump(model, MODELS / f"{name}.joblib", compress=3)
    (MODELS / f"{name}_metrics.json").write_text(json.dumps(metrics, indent=2))


# ============================================================ crop classifier
def train_crop(verbose=True):
    df = pd.read_csv(DATA_RAW / "crop_recommendation.csv")
    X, y = df[CROP_FEATURES], df["label"]
    cv = StratifiedKFold(5, shuffle=True, random_state=42)
    candidates = {
        "Decision Tree": DecisionTreeClassifier(random_state=42),
        "Naive Bayes": GaussianNB(),
        "K-Nearest Neighbours": make_pipeline(StandardScaler(), KNeighborsClassifier(5)),
        "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "SVM (RBF)": make_pipeline(StandardScaler(), SVC(C=10)),
        "Random Forest": RandomForestClassifier(300, random_state=42, n_jobs=-1),
    }
    comparison = []
    for name, m in candidates.items():
        s = cross_val_score(m, X, y, cv=cv, scoring="accuracy", n_jobs=-1)
        comparison.append(dict(model=name, cv_accuracy=round(s.mean(), 4), cv_std=round(s.std(), 4)))
        if verbose:
            print(f"  {name:<22} {s.mean():.4f} ± {s.std():.4f}")
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    rf = RandomForestClassifier(300, random_state=42, n_jobs=-1).fit(Xtr, ytr)
    pred = rf.predict(Xte)
    labels = sorted(y.unique())
    metrics = dict(
        task="Crop recommendation (multi-class classification)",
        dataset="crop_recommendation.csv - 2,200 soil/climate records, 22 crops",
        chosen="Random Forest", comparison=comparison,
        holdout_accuracy=round(accuracy_score(yte, pred), 4),
        holdout_macro_f1=round(f1_score(yte, pred, average="macro"), 4),
        feature_importance=sorted(
            [dict(feature=f, importance=round(float(i), 4)) for f, i in zip(CROP_FEATURES, rf.feature_importances_)],
            key=lambda d: -d["importance"]),
        labels=labels,
        confusion=confusion_matrix(yte, pred, labels=labels).tolist(),
        ranges={f: [float(df[f].min()), float(df[f].max())] for f in CROP_FEATURES},
    )
    rf.fit(X, y)  # final model on all data
    _save("crop_model", rf, metrics)
    return rf, metrics


# ============================================================ yield regressor
YIELD_CAT = ["State_Name", "District_Name", "Crop", "Season", "District_Crop"]
YIELD_FEATURES = YIELD_CAT + ["Crop_Year", "log_area", "prev_yield", "avg3_yield"]
WEATHER_FEATURES = ["rain_mm", "temp_c", "rain_anom_pct", "temp_anom"]
WEATHER_FILE = DATA_RAW / "state_weather_era5.csv"   # created by pipeline/04_fetch_weather.py


def weather_table():
    """State x year x season weather + each value's departure from that state-season's normal."""
    if not WEATHER_FILE.exists():
        return None, None
    w = pd.read_csv(WEATHER_FILE)
    normals = w.groupby(["state", "season"]).agg(rain_normal=("rain_mm", "mean"), temp_normal=("temp_c", "mean"))
    w = w.join(normals, on=["state", "season"])
    w["rain_anom_pct"] = (w.rain_mm / w.rain_normal.clip(lower=1) - 1) * 100
    w["temp_anom"] = w.temp_c - w.temp_normal
    return w, normals.round(2)


def weather_source_label() -> str:
    """e.g. 'ERA5' or 'ERA5 for 23 states, NASA POWER for 10' (pipeline/04 falls back to NASA POWER)."""
    w = pd.read_csv(WEATHER_FILE)
    if "source" not in w:
        return "ERA5"
    n = w.drop_duplicates("state").source.fillna("ERA5").str.split(" ").str[0].value_counts()
    names = {"ERA5": "ERA5", "MERRA-2": "NASA POWER"}
    if len(n) == 1:
        return names.get(n.index[0], n.index[0])
    return ", ".join(f"{names.get(k, k)} for {v} states" for k, v in n.items())


def _yield_frame():
    df = pd.read_parquet(LAKE / "crop_production")
    df["State_Name"] = df["State_Name"].astype(str)
    df["District_Crop"] = df["District_Name"] + "|" + df["Crop"]
    df["log_area"] = np.log1p(df["Area"])
    # time-series features: what this district got for this crop in earlier years
    df = df.sort_values("Crop_Year")
    key = ["District_Name", "Crop", "Season"]
    g = df.groupby(key)["Yield_t_ha"]
    df["prev_yield"] = g.shift(1)
    df["avg3_yield"] = g.transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
    gap = df["Crop_Year"] - df.groupby(key)["Crop_Year"].shift(1)
    df.loc[gap > 3, ["prev_yield"]] = np.nan
    w, _ = weather_table()
    if w is not None:   # join season weather for the same state, crop year and season
        df = df.merge(w[["state", "year", "season"] + WEATHER_FEATURES],
                      left_on=["State_Name", "Crop_Year", "Season"], right_on=["state", "year", "season"],
                      how="left").drop(columns=["state", "year", "season"])
    return df.reset_index(drop=True)


def _yield_pipeline():
    pre = ColumnTransformer([
        ("te", TargetEncoder(target_type="continuous"), ["District_Name", "District_Crop"]),
        ("oe", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, encoded_missing_value=-1),
         ["State_Name", "Crop", "Season"]),
    ], remainder="passthrough")
    return Pipeline([
        ("pre", pre),
        ("hgb", HistGradientBoostingRegressor(max_iter=400, learning_rate=0.08, max_leaf_nodes=63,
                                              categorical_features=[2, 3, 4], random_state=42)),
    ])


def _evaluate(train, test, feats):
    model = _yield_pipeline().fit(train[feats], np.log1p(train["Yield_t_ha"]))
    pred = np.expm1(model.predict(test[feats]))
    true = test["Yield_t_ha"].values
    ape = np.abs(pred - true) / np.maximum(true, 1e-3)
    return pred, dict(r2=round(r2_score(true, pred), 4), r2_log=round(r2_score(np.log1p(true), np.log1p(pred)), 4),
                      mae_t_ha=round(mean_absolute_error(true, pred), 4),
                      median_ape_pct=round(float(np.median(ape) * 100), 1))


def train_yield(verbose=True):
    t0 = time.time()
    df = _yield_frame()
    use_weather = all(c in df.columns for c in WEATHER_FEATURES)
    feats = YIELD_FEATURES + (WEATHER_FEATURES if use_weather else [])
    # honest evaluation: train on the past, test on the future
    train = df[df.Crop_Year <= 2011]
    test = df[df.Crop_Year > 2011]
    true = test["Yield_t_ha"].values
    pred, scores = _evaluate(train, test, feats)
    comparison = None
    if use_weather:
        _, without = _evaluate(train, test, YIELD_FEATURES)
        comparison = dict(without_weather=without, with_weather=scores,
                          weather_coverage_pct=round(float(df["rain_mm"].notna().mean() * 100), 1))
    # baseline: historical average of the same district + crop
    hist = train.groupby("District_Crop")["Yield_t_ha"].mean()
    base = test["District_Crop"].map(hist).fillna(train["Yield_t_ha"].median()).values

    per_crop = []
    for crop in ["Rice", "Wheat", "Maize", "Jowar", "Ragi", "Groundnut", "Sugarcane", "Potato", "Onion"]:
        m = test["Crop"].values == crop
        if m.sum() > 50:
            per_crop.append(dict(crop=crop, n=int(m.sum()), r2=round(r2_score(true[m], pred[m]), 3),
                                 mae=round(mean_absolute_error(true[m], pred[m]), 3)))
    metrics = dict(
        task="Crop yield prediction (regression, t/ha)",
        dataset=f"District crop statistics, India 1997-2015 - {len(df):,} cleaned records"
                + (f" + season rainfall & temperature ({weather_source_label()})" if use_weather else ""),
        chosen="Histogram Gradient Boosting + target encoding",
        split="Train 1997-2011, test 2012-2015 (forecasting unseen years)",
        n_train=len(train), n_test=len(test), **scores,
        baseline_r2=round(r2_score(true, base), 4),
        baseline_mae_t_ha=round(mean_absolute_error(true, base), 4),
        per_crop=per_crop, features=feats, uses_weather=use_weather, weather_comparison=comparison,
    )
    if verbose:
        print(f"  test R2={metrics['r2']}  MAE={metrics['mae_t_ha']} t/ha  (baseline R2={metrics['baseline_r2']})")
        if comparison:
            print(f"  without weather R2={comparison['without_weather']['r2']}  "
                  f"MAE={comparison['without_weather']['mae_t_ha']}  |  with weather R2={scores['r2']}  "
                  f"MAE={scores['mae_t_ha']}")
    model = _yield_pipeline().fit(df[feats], np.log1p(df["Yield_t_ha"]))  # refit on all years

    # metadata that drives the dashboard drop-downs + historical context
    g = df.groupby(["State_Name", "District_Name", "Crop", "Season"]).agg(
        n=("Yield_t_ha", "size"), mean=("Yield_t_ha", "mean"), area=("Area", "median"),
        last=("Crop_Year", "max")).reset_index()
    g = g[g.n >= 3]
    tree = {}
    for r in g.itertuples(index=False):
        tree.setdefault(r.State_Name, {}).setdefault(r.District_Name, {}).setdefault(r.Crop, {})[r.Season] = \
            [round(r.mean, 3), round(float(r.area), 1), int(r.n)]
    hist_series = (df.groupby(["District_Name", "Crop", "Season", "Crop_Year"])["Yield_t_ha"].mean().round(3))
    joblib.dump(hist_series, MODELS / "yield_history.joblib", compress=3)
    (MODELS / "yield_meta.json").write_text(json.dumps(tree))
    normals_file = MODELS / "weather_normals.json"
    if use_weather:
        _, normals = weather_table()
        normals_file.write_text(json.dumps({f"{s}|{se}": [r.rain_normal, r.temp_normal]
                                            for (s, se), r in normals.iterrows()}))
    elif normals_file.exists():
        normals_file.unlink()
    metrics["seconds"] = round(time.time() - t0, 1)
    _save("yield_model", model, metrics)
    return model, metrics


# ============================================================ leaf disease
def train_leaf(verbose=True):
    path = PROCESSED / "leaf_features.csv"
    df = pd.read_csv(path)
    y = df.pop("label")
    df.pop("file")
    X = df.values
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    candidates = {
        "Random Forest": RandomForestClassifier(500, random_state=42, n_jobs=-1),
        "Extra Trees": ExtraTreesClassifier(800, random_state=42, n_jobs=-1),
        "SVM (RBF)": make_pipeline(StandardScaler(), CalibratedClassifierCV(SVC(C=12, gamma="scale"), ensemble=False)),
    }
    comparison, best, best_acc = [], None, -1
    for name, m in candidates.items():
        m.fit(Xtr, ytr)
        p = m.predict(Xte)
        acc = accuracy_score(yte, p)
        comparison.append(dict(model=name, accuracy=round(acc, 4), macro_f1=round(f1_score(yte, p, average="macro"), 4)))
        if verbose:
            print(f"  {name:<14} acc={acc:.4f}")
        if acc > best_acc:
            best, best_acc, best_name, best_pred = m, acc, name, p
    labels = sorted(y.unique())
    per_class = []
    for lab in labels:
        m = yte.values == lab
        per_class.append(dict(label=lab, n=int(m.sum()), recall=round(float((best_pred[m] == lab).mean()), 3)))
    metrics = dict(
        task="Tomato leaf disease detection (image classification, 10 classes)",
        dataset=f"PlantVillage tomato subset - {len(y):,} leaf images",
        features=f"{X.shape[1]} colour + texture features per image (HSV/Lab histograms, symptom pixels, LBP, GLCM)",
        chosen=best_name, comparison=comparison, holdout_accuracy=round(best_acc, 4),
        holdout_macro_f1=round(f1_score(yte, best_pred, average="macro"), 4),
        labels=labels, per_class=per_class,
        confusion=confusion_matrix(yte, best_pred, labels=labels).tolist(),
    )
    best.fit(X, y)
    _save("leaf_model", best, metrics)
    return best, metrics


# ============================================================ loading
def load_or_train(name):
    trainer = dict(crop_model=train_crop, yield_model=train_yield, leaf_model=train_leaf)[name]
    path = MODELS / f"{name}.joblib"
    try:
        import sklearn
        metrics = json.loads((MODELS / f"{name}_metrics.json").read_text())
        if metrics.get("sklearn_version") != sklearn.__version__:
            raise RuntimeError(f"saved with scikit-learn {metrics.get('sklearn_version')}, "
                               f"you have {sklearn.__version__}")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = joblib.load(path)
        return model, metrics
    except Exception as e:  # missing file or scikit-learn version mismatch
        print(f"[models] {name}: {e} - retraining from data (takes up to a minute) ...")
        return trainer(verbose=False)
