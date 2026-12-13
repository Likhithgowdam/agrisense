"""Unsupervised anomaly detection on the live sensor stream.

The rule-based checks in rules.quality_flags catch obvious problems (a sensor
returns nothing, or a value outside the datasheet range). This model learns what
*normal* looks like for this particular field from the stored history and flags
readings that don't fit, even when every value is individually in range: for
example 95 % humidity at 37 °C, soil moisture jumping 40 points in 2 s, or a
loose DS18B20 wire reporting 85 °C.

Method: robust covariance (Minimum Covariance Determinant, scikit-learn
MinCovDet). It fits the "shape" of normal data - means, spreads and how the
sensors move together - while ignoring the most extreme 25 % of training points,
so earlier glitches don't distort the model. Each new reading gets a
Mahalanobis distance: how many "standard deviations" it is from normal,
accounting for correlations between sensors.

Why not Isolation Forest? We tried it first (see README). On smooth sensor time
series its scores saturate: a reading that is extreme in only one of the eight
features is isolated by just ~1 in 8 random splits, so glitches scored no worse
than ordinary daily swings. Robust covariance separated them cleanly
(normal readings < 9, glitches 17 to 1,100 on the same test).

Features: air temperature, humidity, soil-minus-air temperature, and the change
in each of the four sensors since the previous reading. Absolute soil moisture is
left out on purpose - soil drying slowly over hours is normal, not an anomaly.
"""
from __future__ import annotations

import threading

import numpy as np
from sklearn.covariance import MinCovDet

FEATURES = ["air_t", "hum", "soil_t", "soil_pct"]
# sensor resolution: the smallest change each sensor can report (keeps the model
# stable when a value hardly changes, e.g. DHT11 reports whole degrees)
RESOLUTION = np.array([0.5, 1.0, 0.5, 0.5, 1.0, 0.1, 0.5])
MIN_TRAIN = 60          # readings needed before the model starts scoring
RETRAIN_EVERY = 200     # refit on fresh history after this many new readings
WINDOW = 3000           # train on at most this many recent readings


def _rule_flagged(r: dict) -> bool:
    f = r.get("flags") or ""
    f = "; ".join(f) if isinstance(f, list) else f
    return "missing" in f or "outside sensor range" in f


def _complete(r: dict | None) -> bool:
    return r is not None and all(r.get(k) is not None for k in FEATURES)


FEATURE_LABELS = ["air temperature", "humidity", "soil-air temperature gap",
                  "air temperature change", "humidity change", "soil temperature change", "soil moisture change"]


def _vec(r: dict, prev: dict | None) -> list[float]:
    """Weather combination + how much each sensor changed since the previous reading.

    Slow trends (soil drying out over hours) are normal, so absolute soil levels are
    not features; sudden jumps and physically odd combinations are.
    """
    deltas = [float(r[k] - prev[k]) if _complete(prev) else 0.0 for k in FEATURES]
    return [float(r["air_t"]), float(r["hum"]), float(r["soil_t"] - r["air_t"])] + deltas


class AnomalyDetector:
    method = "Robust covariance (MinCovDet) + Mahalanobis distance"

    def __init__(self):
        self.mu = self.inv = self.sd = None
        self.threshold = None
        self.trained_on = 0
        self.since_fit = 0
        self.lock = threading.Lock()

    @property
    def status(self) -> dict:
        return dict(ready=self.mu is not None, trained_on=self.trained_on, min_train=MIN_TRAIN,
                    threshold=round(self.threshold, 1) if self.threshold else None, method=self.method)

    def fit(self, rows: list[dict]) -> bool:
        # learn "normal" only from complete readings that no rule or earlier model flagged
        rows = rows[-WINDOW:]
        # (no need to drop earlier anomalies: the robust fit ignores the most extreme 25 %,
        #  and keeping them lets the model adapt when conditions genuinely change)
        X = [_vec(r, rows[i - 1]) for i, r in enumerate(rows)
             if i and _complete(r) and not _rule_flagged(r)]
        if len(X) < MIN_TRAIN:
            return False
        X = np.array(X, dtype=float)
        rng = np.random.default_rng(0)
        Xj = X + rng.uniform(-0.5, 0.5, X.shape) * RESOLUTION     # de-quantise integer sensor steps
        mcd = MinCovDet(random_state=0, support_fraction=0.75).fit(Xj)
        cov = mcd.covariance_ + np.diag(RESOLUTION ** 2)          # never narrower than sensor resolution
        inv = np.linalg.inv(cov)
        d = np.sqrt(np.einsum("ij,jk,ik->i", X - mcd.location_, inv, X - mcd.location_))
        with self.lock:
            self.mu, self.inv, self.sd = mcd.location_, inv, np.sqrt(np.diag(cov))
            # robust limit: 4.5x the median distance (past glitches in the history can't
            # inflate a median), and never below 12
            self.threshold = float(max(12.0, 4.5 * np.median(d)))
            self.trained_on, self.since_fit = len(X), 0
        return True

    def score(self, r: dict, prev: dict | None) -> tuple[bool, float | None, str | None]:
        with self.lock:
            if self.mu is None or not _complete(r):   # missing values are handled by the rule checks
                return False, None, None
            x = np.array(_vec(r, prev), dtype=float)
            diff = x - self.mu
            dist = float(np.sqrt(diff @ self.inv @ diff))
            is_anom = dist > self.threshold
            reason = None
            if is_anom:
                z = np.abs(diff / self.sd)
                i = int(np.argmax(z))
                if i >= 3:
                    reason = f"sudden {FEATURE_LABELS[i]} ({x[i]:+.1f} in one reading)"
                else:
                    reason = f"{FEATURE_LABELS[i]} {x[i]:.1f} is far from normal (typically {self.mu[i]:.1f})"
                reason += f"; distance {dist:.0f} vs limit {self.threshold:.0f}"
        self.since_fit += 1
        return is_anom, round(dist, 2), reason

    def needs_refit(self) -> bool:
        # retrain often while the model is young, then every RETRAIN_EVERY readings
        return self.mu is None or self.since_fit >= min(RETRAIN_EVERY, max(30, self.trained_on // 2))
