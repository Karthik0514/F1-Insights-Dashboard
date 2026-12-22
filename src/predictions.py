"""Predictions for every race, and an honest record of how they did."""

import hashlib
import json
import logging
import threading
from datetime import datetime, timezone

from . import db, sync, weather
from .ml.race_predictor import EXPERTS, MIN_RACES, MODEL_VERSION, RacePredictor

log = logging.getLogger("f1.predictions")
FIRST_PREDICTED_SEASON = 2024   # leaves the seasons before it for training

_latest = {}                    # {"fingerprint": ..., "model": RacePredictor}
_refreshing = threading.Lock()

ABOUT = {
    "form": ("Recent form", "Starting grid and recent finishes of the driver and team"),
    "clean": ("Form without bad luck", "The same, but breakdowns and crashes do not count"),
    "practice": ("Practice pace", "Recent form plus race pace in practice"),
    "qualifying": ("Qualifying speed", "Gaps in seconds instead of places, plus practice pace"),
}


def _seconds(lap):
    minutes, _, rest = lap.rpartition(":")
    return 60 * int(minutes or 0) + float(rest)


def weekend_pace(season=None, round_=None):
    """What is known before the start: {(season, round): {driver: {gap, long_run}}}."""
    where, params = ("WHERE season=? AND round=?", (season, round_)) if season else ("", ())
    times, out = {}, {}
    for r in db.rows(f"SELECT season, round, driver_id, q1, q2, q3 FROM qualifying {where}", params):
        laps = [_seconds(r[q]) for q in ("q1", "q2", "q3") if r[q]]
        if laps:
            times.setdefault((r["season"], r["round"]), {})[r["driver_id"]] = min(laps)
    for race, laps in times.items():
        fastest = min(laps.values())
        for driver, t in laps.items():
            out.setdefault(race, {})[driver] = {"gap": round(100 * (t / fastest - 1), 4)}
    for r in db.rows(f"""SELECT season, round, driver_id, AVG(long_run) AS pace FROM practice
                         {where} GROUP BY season, round, driver_id""", params):
        if r["pace"] is not None:
            out.setdefault((r["season"], r["round"]), {}).setdefault(
                r["driver_id"], {})["long_run"] = round(r["pace"], 4)
    return out


def load_races():
    """Completed races in order. Drivers who never took the start are left out.

    Entries are sorted by driver id and not by result, so that nothing downstream
    (such as ties between pit-lane starters) can depend on the finishing order.
    """
    races, pace, wet = {}, weekend_pace(), weather.wetness()
    for r in db.rows("""SELECT season, round, driver_id, constructor_id, grid, position,
                               position_text
                        FROM results WHERE kind='race' AND position_text != 'W'
                        ORDER BY season, round, driver_id"""):
        race = races.setdefault((r["season"], r["round"]), {
            "year": r["season"], "round": r["round"], "entries": []})
        race["entries"].append({"driver": r["driver_id"], "constructor": r["constructor_id"],
                                "grid": r["grid"] or 0, "position": r["position"],
                                "finished": r["position_text"].isdigit(),
                                "wet": wet.get((r["season"], r["round"]), 0.0),
                                **pace.get((r["season"], r["round"]), {}).get(r["driver_id"], {})})
    return list(races.values())


def lineup():
    """Drivers and teams from the most recent race, in championship order."""
    return db.rows("""
        SELECT r.driver_id AS driver, r.constructor_id AS constructor
        FROM results r LEFT JOIN standings s ON s.season=r.season AND s.kind='driver'
             AND s.entity_id=r.driver_id
        WHERE r.kind='race' AND (r.season, r.round) =
            (SELECT season, round FROM results WHERE kind='race'
             ORDER BY season DESC, round DESC LIMIT 1)
        ORDER BY s.position IS NULL, s.position""")


def next_race(now=None):
    """The first race that has no result yet and has not long passed."""
    now = now or db.now()
    for race in db.rows("""SELECT * FROM races WHERE NOT EXISTS (
            SELECT 1 FROM results WHERE results.season=races.season
            AND results.round=races.round AND kind='race')
            ORDER BY season, round"""):
        if (now - sync.race_start(race)).days < 3:
            return race
    return None


def upcoming_entries(race):
    """Entry list for a future race, or None if it is not reliably known yet."""
    entries, basis = _entries(race)
    pace = weekend_pace(race["season"], race["round"]).get((race["season"], race["round"]), {})
    if basis == "form" and any("long_run" in p for p in pace.values()):
        basis = "practice"
    return entries and [{**e, **pace.get(e["driver"], {})} for e in entries], basis


def _entries(race):
    quali = db.rows("""SELECT driver_id AS driver, constructor_id AS constructor,
                       position AS grid FROM qualifying WHERE season=? AND round=?
                       ORDER BY position""", (race["season"], race["round"]))
    if len(quali) >= 3:
        return quali, "qualifying"
    started = db.row("SELECT 1 FROM results WHERE season=? AND kind='race'", (race["season"],))
    if started:
        return lineup(), "form"
    return None, None           # teams change over the winter, so do not guess


def refresh():
    """Recompute stored predictions if the data or the model changed."""
    with _refreshing:
        _refresh()


def _refresh():
    races = load_races()
    upcoming = next_race()
    entries, basis = upcoming_entries(upcoming) if upcoming else (None, None)
    sky = upcoming and weather.forecast(upcoming)
    if entries and sky:
        entries = [{**e, "wet": sky["wet"]} for e in entries]
    state = json.dumps([MODEL_VERSION, races, basis, entries,
                        upcoming and [upcoming["season"], upcoming["round"]],
                        sky and {k: v for k, v in sky.items() if k != "updated"}])
    fingerprint = hashlib.sha256(state.encode()).hexdigest()
    if _latest.get("fingerprint") == fingerprint:
        return
    stored = db.row("SELECT COUNT(*) AS n FROM predictions WHERE fingerprint=?", (fingerprint,))
    model = RacePredictor()
    if len(races) < MIN_RACES:
        return
    first = max(MIN_RACES, sum(r["year"] < FIRST_PREDICTED_SEASON for r in races))
    out = [(race["year"], race["round"], "grid", prediction) for race, prediction in
           model.walk(races, first if not stored["n"] else len(races))]
    if not stored["n"]:
        if entries:
            key = (upcoming["season"], upcoming["round"])
            out.append((*key, basis, model.predict(entries, key)))
        with db.connect() as con:
            con.execute("DELETE FROM predictions")
            con.executemany("INSERT INTO predictions VALUES (?,?,?,?)", [
                (s, r, fingerprint, json.dumps({
                    "basis": b, "drivers": p,
                    **({"weather": sky} if sky and (s, r) == (upcoming["season"], upcoming["round"])
                       else {})}))
                for s, r, b, p in out])
        log.info("Stored predictions for %d races", len(out))
    _latest.update(fingerprint=fingerprint, model=model)


def simulate(order):
    """Predict the latest line-up starting in the given order of driver ids."""
    model = _latest.get("model")
    if not model:
        raise ValueError("Predictions are still being prepared. Try again in a minute.")
    teams = {e["driver"]: e["constructor"] for e in lineup()}
    if sorted(order) != sorted(teams):
        raise ValueError("The grid must contain every current driver exactly once.")
    return model.predict([{"driver": d, "constructor": teams[d], "grid": i}
                          for i, d in enumerate(order, 1)])


def get(season, round_):
    found = db.row("SELECT payload FROM predictions WHERE season=? AND round=?", (season, round_))
    return json.loads(found["payload"]) if found else None


def record(season=None):
    """Compare model and grid order with the real results, race by race."""
    actual = {(r["year"], r["round"]): r["entries"] for r in load_races()}
    names = {(r["season"], r["round"]): r["name"] for r in db.rows("SELECT * FROM races")}
    races = []
    for row in db.rows("SELECT * FROM predictions ORDER BY season, round"):
        key = (row["season"], row["round"])
        if key not in actual or (season and key[0] != season):
            continue
        finish = {e["driver"]: e["position"] for e in actual[key]}
        # Rank finishers among starters so that both lists run from 1 to n.
        place = {d: i for i, d in enumerate(sorted(finish, key=finish.get), 1)}
        model = [d["driver"] for d in json.loads(row["payload"])["drivers"]]
        slots = RacePredictor.grid_order(actual[key])
        grid = [e["driver"] for _, e in sorted(zip(slots, actual[key]), key=lambda t: t[0])]
        podium = sorted(place, key=place.get)[:3]
        races.append({"season": key[0], "round": key[1], "name": names[key],
                      "pick": model[0], "winner": podium[0], "hit": model[0] == podium[0],
                      "podium_hits": len(set(model[:3]) & set(podium)),
                      "model": _score(model, place), "grid": _score(grid, place)})
    total = {who: {k: sum(r[who][k] for r in races) / len(races)
                   for k in ("winner", "podium", "error")}
             for who in ("model", "grid")} if races else None
    return {"races": races, "summary": total}


def health():
    """What the model has learned from, and how much it trusts each expert now."""
    model, summary = _latest.get("model"), record()["summary"]
    if db.moment.get() or not model or not summary:
        return None
    season, round_ = model.trained_through
    race = db.row("SELECT name FROM races WHERE season=? AND round=?", (season, round_))
    trust = model.trust()
    return {"through": f"{race['name']} {season}" if race else f"{season} round {round_}",
            "races": len(load_races()), "summary": summary,
            "experts": sorted(({"name": ABOUT[e][0], "about": ABOUT[e][1], "weight": trust[e]}
                               for e in EXPERTS), key=lambda e: -e["weight"])}


def rain_report():
    """What the model has learned about rain: races, how much it calms down, best drivers."""
    model = _latest.get("model")
    if db.moment.get() or not model:        # it knows races the shield is hiding
        return None
    drivers = {d["driver"] for d in lineup()}
    skill = sorted(((model._wet_skill(d), d) for d in drivers
                    if model.history.get(("wet", d))), reverse=True)
    return {"races": len(model.wet_races), "calm": round(model.calm, 2),
            "best": [{"driver": d, "races": len(model.history[("wet", d)]), "skill": round(v, 3)}
                     for v, d in skill[:3] if v > 0]}


def _score(order, place):
    return {"winner": float(place[order[0]] == 1),
            "podium": sum(place[d] <= 3 for d in order[:3]) / 3,
            "error": sum(abs(i - place[d]) for i, d in enumerate(order, 1)) / len(order)}
