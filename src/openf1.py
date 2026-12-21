"""Lap times, tire stints and car telemetry from OpenF1 (CC BY-NC-SA 4.0).

Every finished practice, qualifying and race session since 2023 is downloaded once,
newest first. Only summaries are stored:

    practice    each driver's best lap and long-run pace
    race_laps   lap times, tire stints and pit stops
    telemetry   speed, throttle and brake on each driver's best qualifying lap,
                for the newest season

Everything here is extra. The app works without it.
"""

import json
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import httpx
import numpy as np

from . import db, sync

log = logging.getLogger("f1.openf1")
API = "https://api.openf1.org/v1/"
FIRST_SEASON = 2023
DRY = ("SOFT", "MEDIUM", "HARD")
PRACTICE = ("Practice 1", "Practice 2", "Practice 3")
SAMPLES = 160               # telemetry points kept per lap


class Client:
    """Stays under OpenF1's published limit of 30 requests a minute."""

    def __init__(self):
        self.http = httpx.Client(timeout=60, headers={"User-Agent": "f1-insights/1.0"})
        self.last = 0.0

    def get(self, path, query):
        for attempt in range(5):
            time.sleep(max(0, self.last + 2.1 - time.monotonic()))
            self.last = time.monotonic()
            try:
                r = self.http.get(f"{API}{path}?{query}")
            except httpx.TransportError as exc:
                log.warning("Network error on %s: %s", path, exc)
                continue
            if r.status_code == 404:        # OpenF1's way of saying "no rows"
                return []
            if r.status_code == 200:
                return r.json()
            time.sleep(10 * (attempt + 1))
        raise sync.SyncError(f"OpenF1 is not responding for {path}")


# ------------------------------------------------------------------- matching

def race_for(session):
    """The race weekend a session belongs to, by date."""
    day = datetime.fromisoformat(session["date_start"]).date()
    offsets = (0, -1, 1) if session["session_name"] == "Race" else (0, 1, 2, 3)
    for offset in offsets:
        found = db.row("SELECT season, round FROM races WHERE date=?",
                       ((day + timedelta(days=offset)).isoformat(),))
        if found:
            return found["season"], found["round"]
    return None


def numbers(season, round_):
    """Car number to driver id. Numbers can change between seasons."""
    known = {d["number"]: d["driver_id"] for d in db.rows(
        """SELECT number, driver_id FROM drivers JOIN season_drivers USING (driver_id)
           WHERE season=? AND number IS NOT NULL""", (season,))}
    for r in db.rows("""SELECT number, driver_id FROM results WHERE season=?
                        AND number IS NOT NULL ORDER BY round = ?, round""", (season, round_)):
        known[r["number"]] = r["driver_id"]
    return {int(n): d for n, d in known.items() if n.isdigit()}


# -------------------------------------------------------------------- summaries

def practice_rows(laps, stints):
    """{car number: (best lap, long-run pace, laps)}.

    The best lap is in percent behind the session's fastest. Long runs are stretches
    of five or more steady laps, in percent against others on the same tire.
    """
    times = defaultdict(dict)
    for x in laps:
        if x["lap_duration"]:
            times[x["driver_number"]][x["lap_number"]] = x["lap_duration"]
    if not times:
        return {}
    best = min(min(t.values()) for t in times.values())
    runs = defaultdict(list)
    for s in stints:
        if s["compound"] not in DRY or not s.get("lap_start") or not s.get("lap_end"):
            continue
        run = [times.get(s["driver_number"], {}).get(n) for n in range(s["lap_start"], s["lap_end"] + 1)]
        run = [t for t in run if t and 1.015 * best < t < 1.12 * best]
        steady = [t for t in run if t < 1.02 * np.median(run)]
        if len(steady) >= 5:
            runs[s["compound"]].append((s["driver_number"], 100 * (np.mean(steady) / best - 1),
                                        len(steady)))
    pace = defaultdict(list)
    for group in runs.values():
        if len(group) >= 5:
            middle = np.median([p for _, p, _ in group])
            for car, p, n in group:
                pace[car].append((p - middle, n))
    return {car: (round(100 * (min(t.values()) / best - 1), 3),
                  round(float(np.average([p for p, _ in pace[car]],
                                         weights=[n for _, n in pace[car]])), 3)
                  if car in pace else None, len(t))
            for car, t in times.items()}


def race_events(messages, ids):
    """Safety cars, red flags and penalties: [{lap, kind, on, text, driver}]."""
    out = []
    for m in sorted(messages, key=lambda m: m["date"]):
        text, lap = m["message"].upper(), m["lap_number"] or 1
        if m["category"] == "SafetyCar":
            kind = "VSC" if text.startswith(("VSC", "VIRTUAL")) else "SC"
            if "DEPLOYED" in text:
                out.append({"lap": lap, "kind": kind, "on": True})
            elif "ENDING" in text or "IN THIS LAP" in text:
                out.append({"lap": lap, "kind": kind, "on": False})
        elif text.startswith("RED FLAG"):
            out.append({"lap": lap, "kind": "RED", "on": True})
        found = re.match(r"FIA STEWARDS: ((?:\d+ SECOND TIME|DRIVE THROUGH|STOP-AND-GO) PENALTY) "
                         r"FOR CAR (\d+) \(\w+\)(?: - ([A-Z ]+))?", text)
        if found:
            reason = f" for {found[3].strip().lower()}" if found[3] else ""
            out.append({"lap": lap, "kind": "PENALTY", "on": True, "driver": ids.get(int(found[2])),
                        "text": found[1].lower().replace(" second time", "-second time") + reason})
    return out


def places(laps, positions):
    """{car number: place at the end of each lap}, from the official timing feed."""
    feed, ends = defaultdict(list), defaultdict(dict)
    for p in sorted(positions, key=lambda p: p["date"]):
        feed[p["driver_number"]].append((datetime.fromisoformat(p["date"]), p["position"]))
    for x in sorted(laps, key=lambda x: x["lap_number"]):
        if x["date_start"]:
            start, done = datetime.fromisoformat(x["date_start"]), ends[x["driver_number"]]
            done[x["lap_number"] - 1] = start
            if x["lap_duration"]:
                done[x["lap_number"]] = start + timedelta(seconds=x["lap_duration"])

    def place(car, when):               # places settle within a second of crossing the line
        return next((p for t, p in reversed(feed[car]) if t <= when + timedelta(seconds=1)), None)
    return {car: [place(car, done[n]) if n in done else None for n in range(1, max(done) + 1)]
            for car, done in ends.items()}


def race_rows(laps, stints, pits):
    """{car number: {"laps": [...], "stints": [...], "pits": [...]}}."""
    times, cars = defaultdict(dict), {}
    for x in laps:
        if x["lap_duration"]:
            times[x["driver_number"]][x["lap_number"]] = round(x["lap_duration"], 3)
    for car, t in times.items():
        cars[car] = {"laps": [t.get(n) for n in range(1, max(t) + 1)], "stints": [], "pits": []}
    for s in sorted(stints, key=lambda s: (s["driver_number"], s["stint_number"])):
        if s["driver_number"] in cars and s.get("lap_start") and s.get("lap_end"):
            cars[s["driver_number"]]["stints"].append({
                "tire": s["compound"] or "UNKNOWN", "from": s["lap_start"], "to": s["lap_end"],
                "age": s.get("tyre_age_at_start") or 0})
    for p in sorted(pits, key=lambda p: p["lap_number"] or 0):
        lane = p.get("lane_duration") or p.get("pit_duration")
        if p["driver_number"] in cars and p["lap_number"]:
            cars[p["driver_number"]]["pits"].append({
                "lap": p["lap_number"], "lane": lane, "still": p.get("stop_duration")})
    return cars


def best_laps(laps):
    best = {}
    for x in laps:
        if x["lap_duration"] and x["date_start"] and not x["is_pit_out_lap"]:
            kept = best.get(x["driver_number"])
            if not kept or x["lap_duration"] < kept["lap_duration"]:
                best[x["driver_number"]] = x
    return best


def trace(lap, car):
    """Resample a lap's telemetry to even steps of distance, or None if it has gaps."""
    start = datetime.fromisoformat(lap["date_start"])
    rows = sorted((((datetime.fromisoformat(c["date"]) - start).total_seconds(), c) for c in car),
                  key=lambda r: r[0])
    t = np.array([r[0] for r in rows])
    if len(t) < 100 or np.diff(t).max() > 2 or t[0] > 2 or t[-1] < lap["lap_duration"] - 2:
        return None
    speed = np.array([r[1]["speed"] for r in rows], float)
    moved = np.concatenate([[0], np.cumsum(np.diff(t) * (speed[1:] + speed[:-1]) / 7.2)])
    # The first and last samples are not exactly on the line, so extend to the lap time.
    moved += t[0] * speed[0] / 3.6
    total = moved[-1] + max(0, lap["lap_duration"] - t[-1]) * speed[-1] / 3.6
    at = np.linspace(0, 1, SAMPLES)

    def even(key):
        return np.interp(at, moved / total, [r[1][key] or 0 for r in rows])
    clock = np.interp(at, np.concatenate([[0], moved / total, [1]]),
                      np.concatenate([[0], t, [lap["lap_duration"]]]))
    return {"lap": lap["lap_duration"],
            "sectors": [lap[f"duration_sector_{i}"] for i in (1, 2, 3)],
            "top": int(speed.max()), "full_throttle": round(float(np.mean(even("throttle") > 95)), 3),
            "braking": round(float(np.mean(even("brake") > 0)), 3),
            "speed": [round(v) for v in np.interp(at, moved / total, speed)],
            "throttle": [round(min(v, 100)) for v in even("throttle")],
            "brake": [int(v > 0) for v in even("brake")],
            "time": [round(v, 3) for v in clock]}


# ---------------------------------------------------------------------- storing

def store(key, race, name, table, rows):
    season, round_ = race
    ids = numbers(season, round_)
    with db.connect() as con:
        for car, value in rows.items():
            if car not in ids:
                continue
            if table == "practice":
                con.execute("INSERT OR REPLACE INTO practice VALUES (?,?,?,?,?,?,?)",
                            (season, round_, name, ids[car], *value))
            else:
                con.execute(f"INSERT OR REPLACE INTO {table} VALUES (?,?,?,?)",
                            (season, round_, ids[car], json.dumps(value)))
        con.execute("INSERT OR REPLACE INTO lap_sessions VALUES (?,?,?,?,?)",
                    (key, season, round_, name, int(time.time())))


def add_places(rows, found):
    for car, row in rows.items():
        row["places"] = found.get(car, [])[:len(row["laps"])]


def store_events(race, events):
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO race_events VALUES (?,?,?)", (*race, json.dumps(events)))


def load_session(client, session, race, with_telemetry):
    key, name = session["session_key"], session["session_name"]
    laps = client.get("laps", f"session_key={key}")
    ended = datetime.fromisoformat(session["date_end"])
    if not laps and datetime.now(timezone.utc) - ended < timedelta(days=2):
        return False                                    # not published yet, try again later
    if name in PRACTICE:
        rows = practice_rows(laps, client.get("stints", f"session_key={key}"))
        store(key, race, name, "practice", rows)
    elif name == "Race":
        rows = race_rows(laps, client.get("stints", f"session_key={key}"),
                         client.get("pit", f"session_key={key}"))
        add_places(rows, places(laps, client.get("position", f"session_key={key}")))
        store_events(race, race_events(client.get("race_control", f"session_key={key}"),
                                       numbers(*race)))
        store(key, race, name, "race_laps", rows)
    else:
        rows = {}
        for car, lap in best_laps(laps).items() if with_telemetry else ():
            start = datetime.fromisoformat(lap["date_start"])
            end = start + timedelta(seconds=lap["lap_duration"])
            found = trace(lap, client.get("car_data", (
                f"session_key={key}&driver_number={car}"
                f"&date>={start:%Y-%m-%dT%H:%M:%S.%f}&date<={end:%Y-%m-%dT%H:%M:%S.%f}")))
            if found:
                rows[car] = found
        store(key, race, name, "telemetry", rows)
    return True


def due(sessions, now=None):
    """Finished sessions that are not stored yet, newest first."""
    now = now or datetime.now(timezone.utc)
    # Races stored by an older version of the app lack safety cars and places: load them again.
    have = {r["session_key"] for r in db.rows("""SELECT session_key FROM lap_sessions s
        WHERE name != 'Race' OR EXISTS (SELECT 1 FROM race_events e
                                        WHERE e.season = s.season AND e.round = s.round)""")}
    return sorted((s for s in sessions if s["session_key"] not in have
                   and s["session_name"] in (*PRACTICE, "Qualifying", "Race")
                   and not s.get("is_cancelled")
                   and now - datetime.fromisoformat(s["date_end"]) > timedelta(minutes=40)),
                  key=lambda s: s["date_start"], reverse=True)


def update(stop=lambda: False, loaded=lambda: None):
    """Load everything that is due. Calls loaded() after each session."""
    newest = db.row("SELECT MAX(season) AS s FROM results")["s"]
    if not newest:
        return 0
    client, count = Client(), 0
    current = datetime.now(timezone.utc).year
    done = json.loads(db.get_meta("openf1_complete_2") or "[]")
    for year in range(current, FIRST_SEASON - 1, -1):
        if year in done:
            continue
        waiting, finished = due(client.get("sessions", f"year={year}")), year < current
        for session in waiting:
            if stop():
                return count
            race = race_for(session)
            if race and load_session(client, session, race, race[0] == newest):
                count += 1
                loaded()
            elif race:
                finished = False
        if finished:
            done.append(year)
            with db.connect() as con:
                db.set_meta(con, "openf1_complete_2", json.dumps(done))
    return count


def progress():
    """Stored sessions per season, for the admin page."""
    return db.rows("""SELECT season, COUNT(*) AS sessions, MAX(loaded_at) AS last
                      FROM lap_sessions GROUP BY season ORDER BY season DESC""")
