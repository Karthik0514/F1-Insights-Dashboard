"""Rain: how wet past races were, and the forecast for the next one.

How wet a race was is the share of racing laps driven on intermediate or wet tires,
taken from OpenF1's tire stints (2023 on). The 2021 and 2022 seasons have no stints
here, so their rain races are listed by hand with rough shares.

Forecasts come from Open-Meteo (free, no key, CC BY 4.0). Only the circuit's
coordinates and the race date are sent.
"""

import json
import logging
import time
from datetime import timedelta

import httpx

from . import db, sync

log = logging.getLogger("f1.weather")
FORECAST = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 15          # Open-Meteo forecasts 16 days ahead
WET_TIRES = ("INTERMEDIATE", "WET")
KEEP = 3 * 3600             # seconds a forecast is reused
RETRY = 600                 # seconds to wait after Open-Meteo failed
_failed = {}

# (season, circuit) -> rough share of the race run on rain tires. Belgium 2021 is left
# out: it was two laps behind the safety car, so the result was simply the grid.
EARLY = {(2021, "imola"): 0.45, (2021, "hungaroring"): 0.05, (2021, "sochi"): 0.1,
         (2021, "istanbul"): 1.0, (2022, "imola"): 0.3, (2022, "monaco"): 0.3,
         (2022, "marina_bay"): 0.4, (2022, "suzuka"): 1.0}


def wetness():
    """{(season, round): share of laps on rain tires}, for races known to be wet or dry."""
    out = {}
    laps = {}
    for r in db.rows("SELECT season, round, payload FROM race_laps"):
        total = laps.setdefault((r["season"], r["round"]), [0, 0])
        for stint in json.loads(r["payload"])["stints"]:
            n = stint["to"] - stint["from"] + 1
            total[0] += n
            total[1] += n * (stint["tire"] in WET_TIRES)
    for key, (n, wet) in laps.items():
        if n:
            out[key] = round(wet / n, 3)
    for r in db.rows("SELECT season, round, circuit_id FROM races WHERE season < 2023"):
        out.setdefault((r["season"], r["round"]), EARLY.get((r["season"], r["circuit_id"]), 0.0))
    return out


def outlook(rain, millimeters):
    """A short description and the share of the race we expect on rain tires."""
    # A shower that is likely but light often leaves the race on slicks.
    expected = round(min(1.0, (rain / 100) * min(1.0, 0.35 + millimeters)), 2)
    if rain >= 60 and millimeters >= 0.5:
        text = "Rain is likely"
    elif rain >= 30:
        text = "Showers are possible"
    else:
        text = "Dry"
    return text, expected


def forecast(race, client=None):
    """Weather around the race start, or None when it is too far ahead or unknown.

    {"rain": chance in percent, "mm": rain per hour, "air": °C, "wind": km/h,
     "summary": text, "wet": expected share of the race on rain tires, "updated": time}
    """
    if race.get("lat") is None or race.get("lng") is None or db.moment.get():
        return None                     # no place, or the time machine: no old forecasts
    start = sync.race_start(race)
    if (start - db.now()).days > FORECAST_DAYS or db.now() > start + timedelta(hours=3):
        return None
    key = f"forecast:{race['season']}:{race['round']}"
    kept = db.get_meta(key)
    if kept and time.time() - json.loads(kept)["updated"] < KEEP:
        return json.loads(kept)
    if time.time() - _failed.get(key, 0) < RETRY:
        return json.loads(kept) if kept else None
    try:
        found = _fetch(client or httpx.Client(timeout=10), race, start)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("No forecast for %s: %s", race["name"], exc)
        _failed[key] = time.time()
        return json.loads(kept) if kept else None
    with db.connect() as con:
        db.set_meta(con, key, json.dumps(found))
    return found


def _fetch(client, race, start):
    r = client.get(FORECAST, params={
        "latitude": round(race["lat"], 3), "longitude": round(race["lng"], 3),
        "hourly": "precipitation_probability,precipitation,temperature_2m,wind_speed_10m",
        "timezone": "GMT", "start_date": start.date().isoformat(),
        "end_date": (start + timedelta(hours=3)).date().isoformat()})
    r.raise_for_status()
    hours = r.json()["hourly"]
    # The two hours of the race: the hour it starts and the next one.
    stamp = start.strftime("%Y-%m-%dT%H:00")
    at = hours["time"].index(stamp)
    window = range(at, min(at + 2, len(hours["time"])))

    def most(name):
        values = [hours[name][i] for i in window if hours[name][i] is not None]
        if not values:
            raise ValueError(f"no {name}")
        return max(values)
    rain, mm = most("precipitation_probability"), most("precipitation")
    summary, wet = outlook(rain, mm)
    return {"rain": round(rain), "mm": round(mm, 1), "air": round(most("temperature_2m")),
            "wind": round(most("wind_speed_10m")), "summary": summary, "wet": wet,
            "updated": int(time.time())}
