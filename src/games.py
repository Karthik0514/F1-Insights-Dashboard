"""Daily games. Everybody gets the same challenge, and days change at 00:00 UTC."""

import hashlib
import hmac
import json
import random
import secrets
import sqlite3
import statistics
import time
from datetime import date, datetime, timedelta, timezone

from . import db, predictions, strategy
from .auth import UserError

POINTS = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
FANS_IN_QUICK_RACE = 8


def today():
    return datetime.now(timezone.utc).date().isoformat()


def closes(day):
    return f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()}T00:00:00+00:00"


def _secret():
    """Random key made on first use. It keeps upcoming conditions unpredictable."""
    with db.connect() as con:
        con.execute("INSERT OR IGNORE INTO meta VALUES ('game_secret', ?)",
                    (secrets.token_hex(32),))
    return db.get_meta("game_secret")


def _seed(purpose, day):
    return hmac.new(_secret().encode(), f"{purpose}:{day}".encode(), hashlib.sha256).hexdigest()


def pick_points(pick, podium):
    """10 for a driver in the exact place, 5 for a podium driver in another place."""
    return sum(10 if podium[i] == d else 5 if d in podium else 0
               for i, d in enumerate(pick))


# ------------------------------------------------------------- strategy races

def daily_track(day):
    """The next Grand Prix's track in race week, otherwise a rotation of all tracks."""
    d = date.fromisoformat(day)
    race = db.row("SELECT circuit_id FROM races WHERE date BETWEEN ? AND ? ORDER BY date LIMIT 1",
                  (day, (d + timedelta(days=6)).isoformat()))
    if race and race["circuit_id"] in strategy.TRACKS:
        return race["circuit_id"]
    known = {r["circuit_id"] for r in db.rows("SELECT DISTINCT circuit_id FROM races")}
    tracks = sorted(known & strategy.TRACKS.keys())
    if not tracks:
        raise UserError("Race data is being downloaded for the first time. This page "
                        "will open by itself in about a minute.", 503)
    lap, place = divmod(d.toordinal(), len(tracks))
    random.Random(lap).shuffle(tracks)
    return tracks[place]


def quick_race(track, plan, user):
    """Race against the computer and other fans' latest plans for the track."""
    fans = db.rows("""SELECT users.name, plan, user_id FROM strategy_plans
                      JOIN users ON users.id = user_id WHERE track = ? AND user_id != ?
                      ORDER BY updated_at DESC LIMIT ?""",
                   (track, user["id"] if user else 0, FANS_IN_QUICK_RACE))
    if user:
        with db.connect() as con:
            con.execute("INSERT OR REPLACE INTO strategy_plans VALUES (?,?,?,?)",
                        (user["id"], track, json.dumps(plan), int(time.time())))
    entries = [{"name": user["name"] if user else "You", "plan": plan, "you": True}]
    entries += [{"name": f["name"], "plan": json.loads(f["plan"])} for f in fans]
    entries += rivals(track)
    conditions = strategy.draw_conditions(track, secrets.token_hex(16))
    return _race_view(track, strategy.race(track, entries, conditions), conditions)


def rivals(track):
    """The computer's entries, including the best plan learned from fans so far."""
    learned = db.row("SELECT plan, proven FROM learned_plans WHERE track=?", (track,))
    if not learned:
        return strategy.rivals(track)
    plan = json.loads(learned["plan"])
    out = strategy.rivals(track, plan if learned["proven"] else None)
    if all(plan != r["plan"] for r in out):
        out.append({"name": "Fan Playbook", "plan": plan, "ai": True})
    return out


def learn_plans():
    """Learn from the plans fans have raced: find the best one for every track.

    Plans are judged in simulated races with random safety cars and tire wear, not by
    results against others, so luck or a flood of bad plans cannot teach anything wrong.
    The best fan plan then races as the Fan Playbook. If it is faster on average than
    the AI Strategist's own plan, by more than chance, the AI Strategist adopts it.
    """
    plans = {}
    for r in db.rows("""SELECT track, plan FROM strategy_plans UNION
                        SELECT track, plan FROM daily_entries WHERE day < ?""", (today(),)):
        if r["track"] in strategy.TRACKS:
            plans.setdefault(r["track"], set()).add(r["plan"])
    for track, found in plans.items():
        seen = hashlib.sha256("".join(sorted(found)).encode()).hexdigest()
        old = db.row("SELECT * FROM learned_plans WHERE track=?", (track,))
        if old and old["seen"] == seen:
            continue
        candidates = sorted(found)
        random.shuffle(candidates)
        candidates = candidates[:200] + ([old["plan"]] if old else [])
        trials = [f"learn:{track}:{i}" for i in range(400)]
        # A hundred races pick the plan. Fresh ones measure it, so a lucky pick is exposed.
        best = min(candidates, key=lambda p: sum(
            strategy.times_under(track, json.loads(p), trials[:100])))
        own = strategy.times_under(track, strategy.best_plan(track), trials[100:])
        saved = [a - b for a, b in zip(own, strategy.times_under(
            track, json.loads(best), trials[100:]))]
        gain, spread = statistics.mean(saved), statistics.stdev(saved)
        with db.connect() as con:
            con.execute("INSERT OR REPLACE INTO learned_plans VALUES (?,?,?,?,?,?,?,?)", (
                track, best, round(gain, 2), sum(s > 0 for s in saved) / len(saved),
                gain > 0.02 and gain > 3 * spread / len(saved) ** 0.5,
                len(found), seen, int(time.time())))


def _race_view(track, finishers, conditions):
    return {"track": track, "conditions": conditions, "cars": [
        {"name": c["name"], "ai": c.get("ai", False), "you": c.get("you", False),
         "rank": c["rank"], "gap": c["gap"], "plan": c["plan"], "points": c.get("points"),
         "laps": [round(t, 1) for t in c["laps"]]} for c in finishers]}


def enter_daily(user, day, track, plan):
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO daily_entries VALUES (?,?,?,?)",
                    (user["id"], day, track, json.dumps(plan)))


def settle():
    """Run every finished day that has entries and no result yet."""
    due = db.rows("""SELECT day, MIN(track) AS track FROM daily_entries WHERE day < ?
                     AND day NOT IN (SELECT day FROM daily_races) GROUP BY day""", (today(),))
    for d in due:
        conditions = strategy.draw_conditions(d["track"], _seed("strategy", d["day"]))
        entries = [{"user_id": e["user_id"], "plan": json.loads(e["plan"])} for e in db.rows(
            "SELECT * FROM daily_entries WHERE day=? AND track=?", (d["day"], d["track"]))]
        finishers = strategy.race(d["track"], entries + rivals(d["track"]), conditions)
        try:
            with db.connect() as con:
                con.execute("INSERT INTO daily_races VALUES (?,?,?)",
                            (d["day"], d["track"], json.dumps(conditions)))
                con.executemany("INSERT INTO daily_results VALUES (?,?,?,?,?,?,?)", [
                    (d["day"], f["rank"], f.get("user_id"), f.get("name"), json.dumps(f["plan"]),
                     f["gap"], POINTS[f["rank"] - 1] if f["rank"] <= len(POINTS) else 0)
                    for f in finishers])
        except sqlite3.IntegrityError:
            pass            # another request settled this day first, or an account was deleted


def daily(user):
    settle()
    day = today()
    mine = user and db.row("SELECT plan, track FROM daily_entries WHERE user_id=? AND day=?",
                           (user["id"], day))
    track = daily_track(day)
    last = db.row("SELECT * FROM daily_races ORDER BY day DESC LIMIT 1")
    result = None
    if last:
        table = _daily_table(last["day"])
        result = {"day": last["day"], "track": last["track"],
                  "conditions": json.loads(last["conditions"]), "entries": len(table),
                  "top": table[:10], "mine": next(
                      (r for r in table if user and r["user_id"] == user["id"]), None)}
        for r in table:
            r.pop("user_id")
    return {"day": day, "closes": closes(day), "track": track, "last": result,
            "plan": json.loads(mine["plan"]) if mine and mine["track"] == track else None,
            "entries": db.row("SELECT COUNT(*) AS n FROM daily_entries WHERE day=?", (day,))["n"]}


def _daily_table(day):
    return [{**r, "plan": json.loads(r["plan"]), "name": r["ai"] or r["name"], "ai": bool(r["ai"])}
            for r in db.rows("""SELECT rank, gap, points, plan, ai, user_id, users.name
                FROM daily_results LEFT JOIN users ON users.id = user_id WHERE day = ?
                ORDER BY rank, gap""", (day,))]


def replay(day):
    """Lap by lap data for the first 14 finishers of a settled daily race."""
    settle()
    found = db.row("SELECT * FROM daily_races WHERE day=?", (day,))
    if not found:
        raise UserError("There is no finished race for that day.", 404)
    conditions = json.loads(found["conditions"])
    cars = [{**r, "laps": strategy.run(found["track"], r["plan"], conditions)}
            for r in _daily_table(day)[:14]]
    return _race_view(found["track"], cars, conditions)


def _board(rows):
    """Rank rows of {name, ai, points, played}; equal points share a rank."""
    rows = sorted(rows, key=lambda r: (-r["points"], r["played"], r["name"].lower()))
    for r in rows:
        r["rank"] = 1 + sum(o["points"] > r["points"] for o in rows)
        r["ai"] = bool(r["ai"])
    return rows[:100]


def strategy_board():
    settle()
    return _board(db.rows("""SELECT COALESCE(ai, users.name) AS name, ai IS NOT NULL AS ai,
        SUM(points) AS points, COUNT(*) AS played, SUM(rank = 1) AS wins
        FROM daily_results LEFT JOIN users ON users.id = user_id
        WHERE day LIKE ? GROUP BY user_id, ai""", (today()[:7] + "-%",)))


# --------------------------------------------------------------------- rewind

def rewind_race(day):
    """A past race for the day. The same race cannot return until all were used."""
    races = sorted((r["season"], r["round"]) for r in db.rows(
        """SELECT season, round FROM predictions WHERE EXISTS (SELECT 1 FROM results
           WHERE results.season = predictions.season AND results.round = predictions.round
           AND kind = 'race') ORDER BY season, round"""))[:-1]     # the newest could be a spoiler
    if not races:
        raise UserError("Race data is still being prepared. This page will open by "
                        "itself in a few minutes.", 503)
    lap, place = divmod(date.fromisoformat(day).toordinal(), len(races))
    random.Random(_seed("rewind", str(lap))).shuffle(races)
    return races[place]


def play_rewind(user, day, season, round_, picks, allowed):
    if len(set(picks)) != 3:
        raise UserError("Choose three different drivers.")
    if not set(picks) <= allowed:
        raise UserError("One of those drivers was not in this race.")
    podium = [r["driver_id"] for r in db.rows(
        "SELECT driver_id FROM results WHERE season=? AND round=? AND kind='race' "
        "ORDER BY position LIMIT 3", (season, round_))]
    model = [d["driver"] for d in predictions.get(season, round_)["drivers"][:3]]
    try:
        with db.connect() as con:
            con.execute("INSERT INTO rewinds VALUES (?,?,?,?,?,?,?,?,?)",
                        (user["id"], day, season, round_, *picks, pick_points(picks, podium),
                         pick_points(model, podium)))
    except sqlite3.IntegrityError:
        raise UserError("You already played today. Come back tomorrow.", 409) from None


def rewind_board():
    month = today()[:7] + "-%"
    people = db.rows("""SELECT users.name, 0 AS ai, SUM(points) AS points, COUNT(*) AS played
        FROM rewinds JOIN users ON users.id = user_id WHERE day LIKE ? GROUP BY user_id""", (month,))
    # Today's model score stays hidden, because it would give the answer away.
    model = db.row("""SELECT 'AI model' AS name, 1 AS ai, SUM(p) AS points, COUNT(*) AS played
        FROM (SELECT MAX(model_points) AS p FROM rewinds WHERE day LIKE ? AND day < ?
        GROUP BY day)""", (month, today()))
    return _board(people + ([model] if model["played"] else []))
