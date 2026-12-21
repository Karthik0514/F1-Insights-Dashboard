"""Strategy trends, race pace, telemetry comparisons and reasons for missed predictions."""

import json
from collections import Counter, defaultdict
from functools import lru_cache

import numpy as np

from . import config, db

WET = {"INTERMEDIATE", "WET"}
RED_FLAG = 70               # a longer visit to the pit lane was a red flag, not a stop


# --------------------------------------------------------------------- one race

@lru_cache(maxsize=256)
def _race(path, season, round_, loaded_at):
    """Parsed laps of one race. The unused arguments keep the cache correct."""
    cars = {r["driver_id"]: json.loads(r["payload"]) for r in db.rows(
        "SELECT driver_id, payload FROM race_laps WHERE season=? AND round=?", (season, round_))}
    by_lap = defaultdict(dict)
    for driver, car in cars.items():
        for lap, t in enumerate(car["laps"], 1):
            if t:
                by_lap[lap][driver] = t
    middle = {n: float(np.median(list(v.values()))) for n, v in by_lap.items() if len(v) > 5}
    normal = float(np.median(list(middle.values()))) if middle else 0
    pace = {}
    for driver in cars:
        gaps = [by_lap[n][driver] / m - 1 for n, m in middle.items()
                if n > 2 and m < 1.1 * normal and driver in by_lap[n]
                and by_lap[n][driver] < 1.06 * m]
        if len(gaps) >= 12:
            pace[driver] = 100 * float(np.median(gaps))
    found = db.row("SELECT payload FROM race_events WHERE season=? AND round=?", (season, round_))
    wet = sum(s["to"] - s["from"] + 1 for c in cars.values() for s in c["stints"]
              if s["tire"] in WET)
    ran = sum(len(c["laps"]) for c in cars.values()) or 1
    for car in cars.values():
        stops = [p for p in car["pits"] if (p["lane"] or 0) <= RED_FLAG and p["lap"] > 1]
        car["stops"] = len(stops)
        car["lane"] = sum(p["lane"] or 0 for p in stops)
        car["first_stop"] = stops[0]["lap"] if stops else None
    distance = max((len(c["laps"]) for c in cars.values()), default=0)
    full = [c for c in cars.values() if len(c["laps"]) > 0.9 * distance]
    return {"cars": cars, "pace": pace, "middle": middle,
            "events": json.loads(found["payload"]) if found else [],
            "wet": wet > 0.05 * ran, "lap": normal, "laps": distance,
            "stops": float(np.median([c["stops"] for c in full])) if full else 0,
            "lane": float(np.median([c["lane"] for c in full])) if full else 0}


def race(season, round_):
    found = db.row("""SELECT loaded_at FROM lap_sessions
                      WHERE season=? AND round=? AND name='Race'""", (season, round_))
    if not found:
        return None
    data = _race(str(config.DB_PATH), season, round_, found["loaded_at"])
    return data if data["cars"] else None


# ------------------------------------------------------------------ driver pages

def strategy(driver_id, season):
    """How a driver's races were run, compared with the rest of the field."""
    rounds = db.rows("""SELECT r.round, races.name, races.circuit_id, r.grid, r.position,
        r.position_text, r.points FROM results r JOIN races USING (season, round)
        WHERE r.driver_id=? AND r.season=? AND r.kind='race' ORDER BY r.round""",
                     (driver_id, season))
    out, tires, starts = [], Counter(), Counter()
    first, field_first, stops, field_stops, still, field_still = [], [], [], [], [], []
    for r in rounds:
        data = race(season, r["round"])
        if not data or driver_id not in data["cars"]:
            continue
        car = data["cars"][driver_id]
        out.append({**r, "wet": data["wet"], "stints": car["stints"], "laps": data["laps"],
                    "stops": car["stops"], "field_stops": data["stops"],
                    "pace": round(data["pace"][driver_id], 2) if driver_id in data["pace"] else None})
        if car["stints"]:
            starts[car["stints"][0]["tire"]] += 1
        for s in car["stints"]:
            tires[s["tire"]] += s["to"] - s["from"] + 1
        if r["position_text"].isdigit():
            stops.append(car["stops"])
            field_stops.append(data["stops"])
        others = [c for c in data["cars"].values() if c["first_stop"]]
        if car["first_stop"] and not data["wet"] and len(others) > 5:
            first.append(car["first_stop"] / data["laps"])
            field_first.append(np.median([c["first_stop"] for c in others]) / data["laps"])
        times = [p["still"] for p in car["pits"] if p["still"] and p["still"] < 15]
        every = [p["still"] for c in data["cars"].values() for p in c["pits"]
                 if p["still"] and p["still"] < 15]
        if times and every:
            still += times
            field_still.append(float(np.median(every)))

    def mean(v):
        return round(float(np.mean(v)), 3) if v else None
    return {"races": out, "tires": dict(tires), "starts": dict(starts),
            "stops": mean(stops), "field_stops": mean(field_stops),
            "first_stop": mean(first), "field_first_stop": mean(field_first),
            "still": round(float(np.median(still)), 2) if still else None,
            "field_still": mean(field_still)}


def _teammate(driver_id, season, round_):
    found = db.row("""SELECT b.driver_id FROM results a JOIN results b
        ON a.season=b.season AND a.round=b.round AND a.kind=b.kind
        AND a.constructor_id=b.constructor_id AND a.driver_id!=b.driver_id
        WHERE a.driver_id=? AND a.season=? AND a.round=? AND a.kind='race'""",
                   (driver_id, season, round_))
    return found and found["driver_id"]


def telemetry(driver_id, round_=None, against=None):
    """The driver's best qualifying lap next to somebody else's, plus season trends."""
    mine = db.rows("""SELECT season, round, races.name, circuit_id, payload FROM telemetry
        JOIN races USING (season, round) WHERE driver_id=? ORDER BY season DESC, round DESC""",
                   (driver_id,))
    if not mine:
        return None
    chosen = next((r for r in mine if r["round"] == round_), mine[0])
    season = chosen["season"]
    mine = [r for r in mine if r["season"] == season]
    laps = {r["driver_id"]: json.loads(r["payload"]) for r in db.rows(
        "SELECT driver_id, payload FROM telemetry WHERE season=? AND round=?",
        (season, chosen["round"]))}
    fastest = min(laps, key=lambda d: laps[d]["lap"])
    if against not in laps or against == driver_id:
        mate = _teammate(driver_id, season, chosen["round"])
        against = mate if mate in laps else next(
            (d for d in sorted(laps, key=lambda d: laps[d]["lap"]) if d != driver_id), None)
    trend = []
    for r in reversed(mine):
        field = [json.loads(x["payload"]) for x in db.rows(
            "SELECT payload FROM telemetry WHERE season=? AND round=?", (season, r["round"]))]
        lap = json.loads(r["payload"])
        ran = race(season, r["round"])
        trend.append({
            "round": r["round"], "name": r["name"], "top": lap["top"],
            "top_field": round(float(np.median([x["top"] for x in field]))),
            "gap": round(100 * (lap["lap"] / min(x["lap"] for x in field) - 1), 3),
            "pace": round(ran["pace"][driver_id], 3) if ran and driver_id in ran["pace"] else None})
    return {"season": season, "round": chosen["round"], "name": chosen["name"],
            "circuit_id": chosen["circuit_id"], "against": against, "fastest": fastest,
            "drivers": sorted(laps, key=lambda d: laps[d]["lap"]),
            "lap": laps[driver_id], "other": laps.get(against), "trend": trend}


# ------------------------------------------------------- why a prediction missed

def review(season, round_, predicted, entries):
    """The biggest misses of one race, each with the evidence found for it.

    predicted: driver ids in predicted order. entries: result rows of the starters.
    """
    rows = {e["driver_id"]: e for e in entries}
    order = sorted(rows, key=lambda d: rows[d]["position"])
    place = {d: i for i, d in enumerate(order, 1)}
    guess = {d: i for i, d in enumerate([d for d in predicted if d in rows], 1)}
    data = race(season, round_)
    misses = [d for d in guess if abs(place[d] - guess[d]) >= 4
              and min(place[d], guess[d]) <= 8]
    misses.sort(key=lambda d: (min(place[d], guess[d]) > 3, -abs(place[d] - guess[d])))
    return [{"driver": d, "predicted": guess[d], "finished": place[d],
             **_reasons(d, rows, guess, place, data, season, round_)} for d in misses[:6]]


def _reasons(d, rows, guess, place, data, season, round_):
    worse, found = place[d] > guess[d], []
    out = {x for x in rows if not rows[x]["position_text"].isdigit()}
    if d in out:
        status = rows[d]["status"] or "Retired"
        cause = "" if status in ("Retired", "Finished", "Lapped") else f" ({status.lower()})"
        found.append(("luck", "Was disqualified" if rows[d]["position_text"] in "DE"
                      else f"Did not finish{cause}"))
        return {"reasons": [{"kind": k, "text": t} for k, t in found]}
    if not worse:
        gone = sum(1 for x in out if x in guess and guess[x] < guess[d])
        if gone:
            found.append(("luck", f"{gone} driver{'s' * (gone > 1)} predicted ahead did not finish"))
    car = data and data["cars"].get(d)
    if data and data["wet"]:
        found.append(("weather", "Rain changed the race"))
    if car:
        extra = car["lane"] - data["lane"]
        if worse and extra > 8:
            found.append(("strategy", f"Spent {extra:.0f} s longer in the pit lane than most"))
        if not worse and extra < -8:
            found.append(("strategy", f"Spent {-extra:.0f} s less in the pit lane than most"))
        usual = usual_pace(d, season, round_)
        if d in data["pace"] and usual is not None:
            change = (data["pace"][d] - usual) * data["lap"] / 100
            if worse and change > 0.25:
                found.append(("pace", f"Lapped about {change:.1f} s slower than their recent form"))
            if not worse and change < -0.25:
                found.append(("pace", f"Lapped about {-change:.1f} s faster than their recent form"))
    if not worse and found and found[-1][0] == "luck" and gone < (guess[d] - place[d]) / 2:
        found.append(("unknown", "Most of the gain is not explained by the data"))
    if not found:
        found.append(("unknown", "No clear reason in the data. Traffic or contact are likely"
                      if data else "Lap data for this race is not available"))
    return {"reasons": [{"kind": k, "text": t} for k, t in found]}


def usual_pace(driver_id, season, round_):
    """Average race pace over the driver's previous five races, or None."""
    recent = []
    for r in db.rows("""SELECT season, round FROM race_laps WHERE driver_id=?
        AND (season, round) < (?, ?) ORDER BY season DESC, round DESC LIMIT 5""",
                     (driver_id, season, round_)):
        data = race(r["season"], r["round"])
        if data and driver_id in data["pace"]:
            recent.append(data["pace"][driver_id])
    return float(np.mean(recent)) if len(recent) >= 3 else None
