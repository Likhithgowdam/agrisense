"""STEP 4 - Download 19 years of real weather for every state and add it to the yield model.

Source: Open-Meteo historical archive (ERA5 reanalysis from the European Centre
for Medium-Range Weather Forecasts). Free, no API key. Daily rainfall and mean
temperature for 1-4 farming locations per state, 1997-2016.

The script turns daily weather into one value per state, year and crop season
(Kharif = Jun-Sep, Rabi = Oct-Mar, ...), saves it to data/raw/state_weather_era5.csv,
and then retrains the yield model with and without weather so you can compare.

Run once on a computer with internet (about 10 minutes):
    python pipeline/04_fetch_weather.py

The free API allows 600 "calls" a minute, and 20 years of daily data for one
location counts as about 50 calls, so the script paces itself. Each finished
state is saved in data/raw/weather_cache/, so if it stops you can run it again
and it carries on where it left off.

If Open-Meteo's free hourly limit is used up, the remaining states come from
NASA POWER instead (MERRA-2 reanalysis, also free, no key). Each state keeps one
source for all its years, and the model uses each state's departure from its own
normal, so a state-level difference between the two sources cancels out.
Add --wait to wait for Open-Meteo instead.
"""
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import DATA_RAW  # noqa: E402

OUT = DATA_RAW / "state_weather_era5.csv"
CACHE = DATA_RAW / "weather_cache"
URL = "https://archive-api.open-meteo.com/v1/archive"
NASA_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
ERA5, NASA = "ERA5 (Open-Meteo)", "MERRA-2 (NASA POWER)"
START, END = "1997-01-01", "2016-06-30"
VARIABLES = "precipitation_sum,temperature_2m_mean"
PER_MINUTE = 400          # stay well under the free limit of 600 weighted calls a minute


class RateLimited(Exception):
    pass


CALLS_PER_POINT = 52      # measured: 20 years of daily rain + temperature for one location counts as ~51 calls


def weight(n_points: int) -> float:
    return n_points * CALLS_PER_POINT

# Farming locations per state (lat, lon). Big states use several points spread
# over their main crop regions; their weather is averaged.
STATE_POINTS = {
    "Andaman and Nicobar Islands": [(11.7, 92.7)],
    "Andhra Pradesh": [(15.9, 79.7), (14.5, 78.0), (17.0, 82.0)],
    "Arunachal Pradesh": [(27.9, 95.3)],
    "Assam": [(26.2, 92.9), (26.7, 94.2)],
    "Bihar": [(25.8, 85.5), (25.6, 87.0)],
    "Chandigarh": [(30.73, 76.78)],
    "Chhattisgarh": [(21.3, 81.7), (19.0, 82.0)],
    "Dadra and Nagar Haveli": [(20.2, 73.0)],
    "Goa": [(15.4, 74.0)],
    "Gujarat": [(22.5, 72.5), (21.5, 70.5), (23.5, 69.8)],
    "Haryana": [(29.2, 76.1)],
    "Himachal Pradesh": [(31.8, 77.1)],
    "Jammu and Kashmir": [(33.8, 75.0), (32.7, 74.9)],
    "Jharkhand": [(23.6, 85.3)],
    "Karnataka": [(15.3, 75.7), (13.0, 76.2), (16.8, 76.5), (13.3, 75.0)],
    "Kerala": [(10.4, 76.3)],
    "Madhya Pradesh": [(23.2, 77.4), (22.7, 75.9), (24.2, 80.0), (22.0, 79.0)],
    "Maharashtra": [(19.7, 75.7), (20.9, 77.8), (18.5, 74.0), (17.0, 74.6)],
    "Manipur": [(24.7, 93.9)],
    "Meghalaya": [(25.5, 91.4)],
    "Mizoram": [(23.2, 92.8)],
    "Nagaland": [(26.0, 94.4)],
    "Odisha": [(20.5, 84.4), (21.5, 86.5), (19.0, 83.5)],
    "Puducherry": [(11.9, 79.8)],
    "Punjab": [(30.9, 75.5), (30.2, 74.9)],
    "Rajasthan": [(26.9, 75.8), (26.3, 73.0), (25.2, 75.8), (28.0, 73.3)],
    "Sikkim": [(27.5, 88.5)],
    "Tamil Nadu": [(11.1, 78.7), (9.9, 78.1), (12.9, 79.1)],
    "Telangana": [(17.9, 79.0), (17.4, 78.5)],
    "Tripura": [(23.8, 91.4)],
    "Uttar Pradesh": [(26.8, 80.9), (27.6, 78.0), (25.4, 82.9), (28.5, 79.4)],
    "Uttarakhand": [(29.6, 79.0)],
    "West Bengal": [(23.3, 87.9), (22.6, 88.4), (25.5, 88.1)],
}

# Crop season windows for crop year Y. Offsets in months from January of Y;
# months 13-15 mean Jan-Mar of Y+1 (Rabi and Winter crops are harvested next year).
SEASONS = {
    "Kharif": range(6, 10),          # Jun-Sep (south-west monsoon)
    "Rabi": range(10, 16),           # Oct-Mar
    "Winter": range(11, 15),         # Nov-Feb
    "Summer": range(3, 7),           # Mar-Jun
    "Autumn": range(8, 12),          # Aug-Nov
    "Whole Year": range(1, 13),      # Jan-Dec
}


def fetch(points):
    q = dict(latitude=",".join(str(p[0]) for p in points), longitude=",".join(str(p[1]) for p in points),
             start_date=START, end_date=END, daily=VARIABLES, timezone="Asia/Kolkata")
    url = URL + "?" + urllib.parse.urlencode(q)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                data = json.loads(r.read().decode())
            data = data if isinstance(data, list) else [data]
            frames = []
            for d in data:
                frames.append(pd.DataFrame({"date": pd.to_datetime(d["daily"]["time"]),
                                            "rain": d["daily"]["precipitation_sum"],
                                            "temp": d["daily"]["temperature_2m_mean"]}))
            df = pd.concat(frames).groupby("date", as_index=False).mean()   # average the state's points
            return df
        except urllib.error.HTTPError as e:
            if e.code != 429:
                wait = 10 * (attempt + 1)
                print(f"    server error {e.code}, retry in {wait}s")
                time.sleep(wait)
                continue
            try:
                reason = json.loads(e.read().decode()).get("reason", "")
            except Exception:
                reason = ""
            if "hour" in reason.lower() or "day" in reason.lower() or "daily" in reason.lower():
                raise RateLimited(reason or "API limit reached")
            print("    the free API's per-minute limit was reached; waiting 65s ...")
            time.sleep(65)
        except Exception as e:
            wait = 10 * (attempt + 1)
            print(f"    retry in {wait}s ({type(e).__name__}: {e})")
            time.sleep(wait)
    raise RuntimeError("Open-Meteo archive not reachable - check your internet connection")


def fetch_nasa(points):
    """Same daily rain and mean temperature from NASA POWER, one request per location."""
    frames = []
    for lat, lon in points:
        q = dict(parameters="PRECTOTCORR,T2M", community="AG", latitude=lat, longitude=lon,
                 start=START.replace("-", ""), end=END.replace("-", ""), format="JSON")
        url = NASA_URL + "?" + urllib.parse.urlencode(q)
        for attempt in range(5):
            try:
                with urllib.request.urlopen(url, timeout=180) as r:
                    d = json.loads(r.read().decode())
                break
            except Exception as e:
                wait = 15 * (attempt + 1)
                print(f"    NASA POWER: retry in {wait}s ({type(e).__name__}: {e})")
                time.sleep(wait)
        else:
            raise RuntimeError("NASA POWER not reachable - check your internet connection")
        par = d["properties"]["parameter"]
        rain, temp = par.get("PRECTOTCORR") or par.get("PRECTOT"), par["T2M"]
        days = sorted(temp)
        df = pd.DataFrame({"date": pd.to_datetime(days, format="%Y%m%d"),
                           "rain": [rain.get(k) for k in days], "temp": [temp[k] for k in days]})
        df[["rain", "temp"]] = df[["rain", "temp"]].astype(float).mask(lambda x: x <= -990)   # -999 = missing
        frames.append(df)
        time.sleep(1)
    return pd.concat(frames).groupby("date", as_index=False).mean()


def seasonal(daily: pd.DataFrame, state: str) -> list[dict]:
    daily = daily.dropna()
    m = daily.assign(y=daily.date.dt.year, mo=daily.date.dt.month).groupby(["y", "mo"]).agg(
        rain=("rain", "sum"), temp=("temp", "mean"), days=("rain", "size")).reset_index()
    m["k"] = m.y * 12 + m.mo
    lookup = m.set_index("k")
    rows = []
    for year in range(1997, 2016):
        for season, months in SEASONS.items():
            ks = [(year + (mo - 1) // 12) * 12 + ((mo - 1) % 12 + 1) for mo in months]
            sub = lookup.reindex(ks).dropna()
            if len(sub) < len(ks):
                continue
            rows.append(dict(state=state, year=year, season=season,
                             rain_mm=round(float(sub.rain.sum()), 1), temp_c=round(float(sub.temp.mean()), 2)))
    return rows


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    todo = [st for st in STATE_POINTS if not (CACHE / f"{st}.json").exists()]
    calls = sum(weight(len(STATE_POINTS[st])) for st in todo)
    print(f"Downloading ERA5 daily weather {START} to {END} for {len(STATE_POINTS)} states "
          f"({len(STATE_POINTS) - len(todo)} already saved).")
    if todo:
        print(f"The free API counts this as about {calls:,.0f} calls, so it paces itself: "
              f"about {math.ceil(calls / PER_MINUTE) + 2} minutes.")
    rows = []
    use_nasa = "--nasa" in sys.argv
    t0 = time.time()
    for i, (state, pts) in enumerate(STATE_POINTS.items(), 1):
        f = CACHE / f"{state}.json"
        if f.exists():
            rows += json.loads(f.read_text())
            continue
        print(f"  [{i:>2}/{len(STATE_POINTS)}] {state} ({len(pts)} location{'s' if len(pts) > 1 else ''})")
        t = time.time()
        if use_nasa:
            got = seasonal(fetch_nasa(pts), state)
        else:
            for tries in range(16):               # --wait: wait for the hourly limit to reset (up to ~80 minutes)
                try:
                    got = seasonal(fetch(pts), state)
                    break
                except RateLimited as e:
                    done = len(STATE_POINTS) - len(todo) + todo.index(state)
                    if "--wait" not in sys.argv:
                        print(f"    Open-Meteo: {e}\n    Getting the remaining states from NASA POWER instead ...")
                        use_nasa = True
                        got = seasonal(fetch_nasa(pts), state)
                        break
                    if "day" in str(e).lower() or tries == 15:
                        print(f"\nStopped: {e}\n{done} of {len(STATE_POINTS)} states are saved in {CACHE}."
                              "\nRun this script again later and it will carry on.")
                        sys.exit(1)
                    if tries == 0:
                        print(f"    {e}\n    {done} of {len(STATE_POINTS)} states are saved. Leave this window open: the script tries"
                              " again every 5 minutes until the limit resets (Ctrl+C stops it; saved states are kept).")
                    time.sleep(300)
                    print(f"    trying {state} again ({time.strftime('%H:%M')}) ...")
                t = time.time()
        src = NASA if use_nasa else ERA5
        got = [dict(r, source=src) for r in got]
        f.write_text(json.dumps(got))
        rows += got
        if not use_nasa:
            time.sleep(max(0.0, weight(len(pts)) / PER_MINUTE * 60 - (time.time() - t)))   # stay under the limit
    df = pd.DataFrame(rows)
    if "source" not in df:
        df["source"] = ERA5
    df["source"] = df["source"].fillna(ERA5)            # states saved before sources were recorded
    df.to_csv(OUT, index=False)
    print(f"\nSaved {len(df):,} state-year-season rows to {OUT} in {time.time() - t0:.0f}s")
    print(df.drop_duplicates("state").source.value_counts().rename("states").to_string())
    print(df[df.season == "Kharif"].groupby("state").rain_mm.mean().round(0).sort_values().tail(5).to_string())

    if "--no-train" not in sys.argv:
        print("\nRetraining the yield model with weather features ...")
        from agrisense import models
        models.train_yield()
        print("Done. Restart the server to use the weather-aware model.")
