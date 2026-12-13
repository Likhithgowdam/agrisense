"""Agronomic decision rules that turn live weather + soil readings into advice.

These are transparent, threshold-based models (the kind used in published
disease-forecasting systems such as Smith Periods / BLITECAST for late blight),
kept separate from the ML models on purpose: they need no training data and
every number can be explained.
"""
from __future__ import annotations

import math

import pandas as pd

from . import DATA_RAW

# ----------------------------------------------------------------- physics
def dew_point(t: float, rh: float) -> float:
    a, b = 17.27, 237.7
    g = (a * t) / (b + t) + math.log(max(rh, 1) / 100.0)
    return round((b * g) / (a - g), 1)


def vpd_kpa(t: float, rh: float) -> float:
    """Vapour-pressure deficit: how strongly air pulls water out of leaves."""
    es = 0.6108 * math.exp(17.27 * t / (t + 237.3))
    return round(es * (1 - rh / 100.0), 2)


def soil_pct(raw: float, dry: float, wet: float) -> float:
    """Resistive/capacitive probes read HIGH when dry and LOW when wet."""
    if dry == wet:
        return 0.0
    pct = (dry - raw) / (dry - wet) * 100.0
    return round(min(100.0, max(0.0, pct)), 1)


def soil_band(pct: float) -> str:
    if pct < 20:
        return "Very dry"
    if pct < 40:
        return "Dry"
    if pct < 70:
        return "Optimal"
    if pct < 85:
        return "Moist"
    return "Saturated"


# ------------------------------------------------------- fuzzy-ish scoring
def _trap(x: float, a: float, b: float, c: float, d: float) -> float:
    """Trapezoid membership: 0 below a, ramps to 1 at b..c, back to 0 at d."""
    if x is None:
        return 0.0
    if x <= a or x >= d:
        return 0.0
    if b <= x <= c:
        return 1.0
    if x < b:
        return (x - a) / (b - a)
    return (d - x) / (d - c)


def _level(score: float) -> str:
    return "High" if score >= 65 else "Moderate" if score >= 35 else "Low"


DISEASE_RULES = [
    # name, pathogen, crops, temp trapezoid, humidity trapezoid, uses soil?, note
    ("Late blight", "Phytophthora infestans", "Tomato, potato",
     (8, 12, 22, 27), (80, 90, 100, 101),
     "Cool + RH >= 90% for long spells (Smith Period). Spreads within days."),
    ("Early blight", "Alternaria solani", "Tomato, potato",
     (18, 24, 29, 34), (70, 85, 100, 101),
     "Warm, humid nights with leaf wetness."),
    ("Bacterial leaf spot", "Xanthomonas spp.", "Tomato, chilli",
     (20, 24, 30, 35), (75, 85, 100, 101),
     "Warm, wet weather; spread by rain splash."),
    ("Powdery mildew", "Erysiphe / Leveillula", "Tomato, grapes, cucurbits",
     (15, 20, 28, 33), (35, 45, 70, 80),
     "Warm days, moderate humidity, dry leaves."),
    ("Spider mites", "Tetranychus urticae", "Tomato, cotton, beans",
     (26, 30, 40, 45), (0, 1, 45, 60),
     "Hot and dry air; populations explode above 30 C."),
]


def disease_risk(air_t, hum, soil_pct_val=None, soil_t=None, humid_fraction=None, crop=None):
    """Return a list of disease-risk dicts sorted by score.

    humid_fraction: share of recent readings with RH >= 90 % (persistence of
    wetness matters more than one humid reading).
    """
    out = []
    if air_t is None or hum is None:
        return out
    for name, pathogen, crops, tz, hz, note in DISEASE_RULES:
        s = _trap(air_t, *tz) * _trap(hum, *hz)
        if name in ("Late blight", "Early blight", "Bacterial leaf spot") and humid_fraction is not None:
            s *= 0.55 + 0.45 * humid_fraction  # persistence boosts / dampens
        score = round(100 * s)
        out.append(dict(name=name, pathogen=pathogen, crops=crops, score=score,
                        level=_level(score), why=note))
    if soil_pct_val is not None and crop != "rice":  # flooded paddy is normal for rice
        st = soil_t if soil_t is not None else air_t
        s = _trap(soil_pct_val, 70, 85, 100, 101) * _trap(st, 10, 15, 28, 34)
        score = round(100 * s)
        out.append(dict(name="Root rot / damping-off", pathogen="Pythium, Fusarium",
                        crops="Seedlings, vegetables", score=score, level=_level(score),
                        why="Waterlogged soil starves roots of oxygen."))
    return sorted(out, key=lambda r: -r["score"])


# --------------------------------------------------------------- advisors
_REQ = None


def crop_requirements() -> pd.DataFrame:
    global _REQ
    if _REQ is None:
        df = pd.read_csv(DATA_RAW / "crop_npk_requirements.csv", index_col=0)
        _REQ = df.set_index("Crop")
    return _REQ


# Target volumetric soil moisture (% of the calibrated wet reading) per crop.
# Agronomic rule-of-thumb values; paddy rice is kept near saturation.
TARGET_MOISTURE = {
    "rice": 80, "jute": 70, "banana": 65, "coconut": 60, "coffee": 60, "watermelon": 60,
    "maize": 55, "muskmelon": 55, "apple": 55, "orange": 55, "papaya": 55, "grapes": 50,
    "cotton": 50, "kidneybeans": 50, "pigeonpeas": 45, "mungbean": 45, "blackgram": 45,
    "pomegranate": 45, "mango": 45, "chickpea": 40, "lentil": 40, "mothbeans": 35,
}


def irrigation_advice(soil_pct_val, air_t, hum, crop=None, rain_next_24h=None):
    target = float(TARGET_MOISTURE.get(crop, 50))
    lo, hi = target - 10, target + 15
    v = vpd_kpa(air_t, hum) if air_t is not None and hum is not None else None
    rain = rain_next_24h or 0.0
    if soil_pct_val is None:
        return dict(action="Check sensor", level="warn", target=target,
                    reason="No soil-moisture reading.")
    if soil_pct_val < lo:
        if rain >= 5:
            return dict(action="Wait for rain", level="info", target=target,
                        reason=f"Soil is dry ({soil_pct_val:.0f}% vs {target:.0f}% target) but "
                               f"{rain:.0f} mm rain is forecast in 24 h - save water.")
        deficit = target - soil_pct_val
        mins = round(min(60, 5 + deficit * 0.9 + (v or 1) * 4))
        return dict(action=f"Irrigate ~{mins} min", level="alert", target=target,
                    reason=f"Soil {soil_pct_val:.0f}% is below the {target:.0f}% target"
                           + (f"; VPD {v} kPa means fast water loss." if v and v > 1.5 else "."))
    if soil_pct_val > hi + 10:
        return dict(action="Stop irrigation / drain", level="alert", target=target,
                    reason=f"Soil {soil_pct_val:.0f}% is waterlogged - risk of root rot and N leaching.")
    if soil_pct_val > hi:
        return dict(action="Skip next irrigation", level="info", target=target,
                    reason=f"Soil {soil_pct_val:.0f}% is above target {target:.0f}%.")
    return dict(action="No irrigation needed", level="ok", target=target,
                reason=f"Soil {soil_pct_val:.0f}% is within the {lo:.0f}-{hi:.0f}% band.")


FERT_TIPS = {
    "N": ("Nitrogen", "urea, compost or green manure", "skip N top-dressing; plant a cereal to use it up"),
    "P": ("Phosphorus", "DAP / single super phosphate or bone meal", "avoid P fertilisers; excess locks up zinc"),
    "K": ("Potassium", "muriate of potash (MOP) or wood ash", "avoid K for this season; it limits Mg uptake"),
}


def fertilizer_advice(crop, n, p, k):
    req = crop_requirements()
    if crop not in req.index:
        return []
    out = []
    for key, have in (("N", n), ("P", p), ("K", k)):
        need = float(req.loc[crop, key])
        diff = have - need
        name, add, cut = FERT_TIPS[key]
        if abs(diff) <= 10:
            out.append(dict(nutrient=name, status="Balanced", have=have, need=need, tip="Maintain current dose."))
        elif diff < 0:
            out.append(dict(nutrient=name, status="Low", have=have, need=need, tip=f"Add {abs(diff):.0f} units via {add}."))
        else:
            out.append(dict(nutrient=name, status="High", have=have, need=need, tip=f"{diff:.0f} units above need - {cut}."))
    return out


def soil_temp_advice(soil_t):
    if soil_t is None:
        return None
    if soil_t < 10:
        return "Soil too cold for most seeds to germinate - delay sowing or mulch."
    if soil_t < 18:
        return "Cool soil: good for wheat, peas, chickpea; slow for warm-season crops."
    if soil_t <= 32:
        return "Ideal germination range for rice, maize, cotton and vegetables."
    if soil_t <= 38:
        return "Hot soil: irrigate in early morning and mulch to protect roots."
    return "Soil heat stress - shade or mulch immediately."


# ------------------------------------------------------- data veracity
SENSOR_LIMITS = {          # physical range of each sensor (datasheets)
    "air_t": (0, 50),      # DHT11
    "hum": (20, 95),       # DHT11
    "soil_t": (-55, 125),  # DS18B20
    "soil_raw": (0, 1023), # 10-bit ADC
}


def quality_flags(reading: dict, history: list[dict]) -> list[str]:
    flags = []
    for key, (lo, hi) in SENSOR_LIMITS.items():
        v = reading.get(key)
        if v is None:
            flags.append(f"{key}: missing (sensor not responding)")
        elif not lo <= v <= hi:
            flags.append(f"{key}: {v} outside sensor range {lo}-{hi}")
    if len(history) >= 10:
        # z-score test with a physical minimum jump, so normal noise never triggers it
        for key, min_jump in (("air_t", 6), ("hum", 25), ("soil_t", 5)):
            vals = [h[key] for h in history[-30:] if h.get(key) is not None]
            v = reading.get(key)
            if v is None or len(vals) < 10:
                continue
            m = sum(vals) / len(vals)
            sd = (sum((x - m) ** 2 for x in vals) / len(vals)) ** 0.5
            if abs(v - m) > max(4 * sd, min_jump):
                flags.append(f"{key}: sudden change to {v} (recent mean {m:.1f}) - check the sensor if unexpected")
    return flags
