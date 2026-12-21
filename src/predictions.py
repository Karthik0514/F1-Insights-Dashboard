"""Predictions for every race, and an honest record of how they did."""

import hashlib
import json
import logging
from datetime import datetime, timezone

from . import db, sync
from .ml.race_predictor import MODEL_VERSION, RacePredictor

log = logging.getLogger("f1.predictions")
FIRST_PREDICTED_SEASON = 2024   # leaves the seasons before it for training

_latest = {}                    # {"fingerprint": ..., "model": RacePredictor}


def load_races():
    """Completed races in order. Drivers who never took the start are left out.

    Entries are sorted by driver id and not by result, so that nothing downstream
    (such as ties between pit-lane starters) can depend on the finishing order.
    """
    races = {}
    for r in db.rows("""SELECT season, round, driver_id, constructor_id, grid, position
                        FROM results WHERE kind='race' AND position_text != 'W'
                        ORDER BY season, round, driver_id"""):
        race = races.setdefault((r["season"], r["round"]), {
            "year": r["season"], "round": r["round"], "entries": []})
        race["entries"].append({"driver": r["driver_id"], "constructor": r["constructor_id"],
                                "grid": r["grid"] or 0, "position": r["position"]})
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
    now = now or datetime.now(timezone.utc)
    for race in db.rows("""SELECT * FROM races WHERE NOT EXISTS (
            SELECT 1 FROM results WHERE results.season=races.season
            AND results.round=races.round AND kind='race')
            ORDER BY season, round"""):
        if (now - sync.race_start(race)).days < 3:
            return race
    return None


def upcoming_entries(race):
    """Entry list for a future race, or None if it is not reliably known yet."""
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
    races = load_races()
    upcoming = next_race()
    entries, basis = upcoming_entries(upcoming) if upcoming else (None, None)
    state = json.dumps([MODEL_VERSION, races, basis, entries,
                        upcoming and [upcoming["season"], upcoming["round"]]])
    fingerprint = hashlib.sha256(state.encode()).hexdigest()
    if _latest.get("fingerprint") == fingerprint:
        return
    stored = db.row("SELECT COUNT(*) AS n FROM predictions WHERE fingerprint=?", (fingerprint,))
    model = RacePredictor()
    if not stored["n"]:
        out = []
        for i, race in enumerate(races):
            if race["year"] < FIRST_PREDICTED_SEASON or i < 10:
                continue
            model.train(races[:i])
            known = [{k: e[k] for k in ("driver", "constructor", "grid")} for e in race["entries"]]
            out.append((race["year"], race["round"], "grid",
                        model.predict(known, (race["year"], race["round"]))))
    if len(races) < 10:
        return
    model.train(races)
    if not stored["n"]:
        if entries:
            key = (upcoming["season"], upcoming["round"])
            out.append((*key, basis, model.predict(entries, key)))
        with db.connect() as con:
            con.execute("DELETE FROM predictions")
            con.executemany("INSERT INTO predictions VALUES (?,?,?,?)", [
                (s, r, fingerprint, json.dumps({"basis": b, "drivers": p}))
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


def _score(order, place):
    return {"winner": float(place[order[0]] == 1),
            "podium": sum(place[d] <= 3 for d in order[:3]) / 3,
            "error": sum(abs(i - place[d]) for i, d in enumerate(order, 1)) / len(order)}
