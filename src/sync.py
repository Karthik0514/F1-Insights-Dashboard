"""Copy F1 data from the Jolpica API into the local database.

Each season is downloaded completely, checked, and only then swapped in within
one transaction, so readers never see a partial or inconsistent season.
"""

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx

from . import config, db

log = logging.getLogger("f1.sync")
PAGE = 100
SESSION_KEYS = [
    "FirstPractice", "SecondPractice", "ThirdPractice",
    "SprintQualifying", "SprintShootout", "Sprint", "Qualifying",
]


class SyncError(RuntimeError):
    pass


class Client:
    """Small API client that stays under the published 4 requests/second."""

    def __init__(self):
        self.http = httpx.Client(timeout=30, headers={"User-Agent": "f1-insights/1.0"})
        self.last = 0.0

    def get(self, path, offset=0):
        for attempt in range(5):
            time.sleep(max(0, self.last + 0.35 - time.monotonic()))
            self.last = time.monotonic()
            try:
                r = self.http.get(f"{config.API_BASE}/{path}.json",
                                  params={"limit": PAGE, "offset": offset})
            except httpx.TransportError as exc:
                log.warning("Network error on %s: %s", path, exc)
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                wait = r.headers.get("Retry-After", "")
                time.sleep(min(int(wait) if wait.isdigit() else 2 ** attempt, 60))
                continue
            if r.status_code != 200:
                raise SyncError(f"{path}: HTTP {r.status_code}")
            return r.json()["MRData"]
        raise SyncError(f"{path}: the F1 data service is not responding")

    def races(self, path, key=None):
        """All races for a path. Races split across pages come back in parts."""
        offset, parts, count = 0, [], 0
        while True:
            data = self.get(path, offset)
            page = data["RaceTable"]["Races"]
            parts += page
            count += sum(len(r[key]) for r in page) if key else len(page)
            offset += PAGE
            if offset >= int(data["total"]):
                break
        if count != int(data["total"]):
            raise SyncError(f"{path}: expected {data['total']} rows, received {count}")
        return parts

    def standings(self, season, kind):
        data = self.get(f"{season}/{kind}standings")
        lists = data["StandingsTable"]["StandingsLists"]
        return lists[0][f"{kind.capitalize()}Standings"] if lists else []


def _int(value):
    return int(value) if value not in (None, "") else None


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def download(client, season):
    """Fetch one season and return rows ready to insert."""
    out = {"races": [], "results": [], "qualifying": [], "standings": [],
           "season_drivers": [], "drivers": {}, "constructors": {}}

    for r in client.races(f"{season}/races"):
        c = r["Circuit"]
        out["races"].append((
            season, int(r["round"]), r["raceName"], c["circuitId"], c["circuitName"],
            c["Location"]["locality"], c["Location"]["country"], r["date"], r.get("time"),
            json.dumps({k: r[k] for k in SESSION_KEYS if k in r}),
            _float(c["Location"].get("lat")), _float(c["Location"].get("long"))))
    if not out["races"]:
        return out

    def remember(d, c):
        out["drivers"][d["driverId"]] = (
            d["driverId"], d.get("code") or d["familyName"][:3].upper(),
            d.get("permanentNumber"), d["givenName"], d["familyName"],
            d.get("nationality"), d.get("dateOfBirth"))
        if c:
            out["constructors"][c["constructorId"]] = (
                c["constructorId"], c["name"], c.get("nationality"))

    for d in client.get(f"{season}/drivers")["DriverTable"]["Drivers"]:
        remember(d, None)
        out["season_drivers"].append((season, d["driverId"]))

    for kind, path, key in (("race", "results", "Results"),
                            ("sprint", "sprint", "SprintResults")):
        for r in client.races(f"{season}/{path}", key):
            for x in r[key]:
                remember(x["Driver"], x["Constructor"])
                out["results"].append((
                    season, int(r["round"]), kind, x["Driver"]["driverId"],
                    x["Constructor"]["constructorId"], x.get("number"), _int(x.get("grid")),
                    int(x["position"]), x["positionText"], float(x["points"]),
                    _int(x.get("laps")), x.get("status"),
                    x.get("Time", {}).get("time"),
                    _int(x.get("FastestLap", {}).get("rank"))))

    for r in client.races(f"{season}/qualifying", "QualifyingResults"):
        for x in r["QualifyingResults"]:
            remember(x["Driver"], x["Constructor"])
            out["qualifying"].append((
                season, int(r["round"]), x["Driver"]["driverId"],
                x["Constructor"]["constructorId"], int(x["position"]),
                x.get("Q1") or None, x.get("Q2") or None, x.get("Q3") or None))

    for kind in ("driver", "constructor"):
        for x in client.standings(season, kind):
            entity = x["Driver" if kind == "driver" else "Constructor"][f"{kind}Id"]
            out["standings"].append((season, kind, entity, _int(x.get("position")),
                                     float(x["points"]), int(x["wins"])))
    return out


def check(data):
    """Cross-check a season. Returns readable problems; an empty list is good."""
    problems = []
    rounds = {r[1] for r in data["races"]}
    by_race, points, wins = {}, {}, {}
    for r in data["results"]:
        by_race.setdefault((r[1], r[2]), []).append(r)
        points[r[3]] = points.get(r[3], 0) + r[9]
        wins[r[3]] = wins.get(r[3], 0) + (r[2] == "race" and r[7] == 1)
    for (rnd, kind), entries in sorted(by_race.items()):
        if rnd not in rounds:
            problems.append(f"round {rnd} {kind}: not in the calendar")
        if sorted(e[7] for e in entries) != list(range(1, len(entries) + 1)):
            problems.append(f"round {rnd} {kind}: finishing positions are not 1 to {len(entries)}")
        if len({e[3] for e in entries}) != len(entries):
            problems.append(f"round {rnd} {kind}: a driver is listed twice")
    for _, kind, entity, _, pts, won in data["standings"]:
        if kind == "driver":
            if abs(points.get(entity, 0) - pts) > 0.01:
                problems.append(f"{entity}: standings say {pts:g} points, "
                                f"results add up to {points.get(entity, 0):g}")
            if wins.get(entity, 0) != won:
                problems.append(f"{entity}: standings say {won} wins, "
                                f"results show {wins.get(entity, 0)}")
    return problems


def store(season, data):
    problems = check(data)
    with db.connect() as con:
        for table in ("races", "results", "qualifying", "standings", "season_drivers"):
            con.execute(f"DELETE FROM {table} WHERE season = ?", (season,))
            if data[table]:
                marks = ",".join("?" * len(data[table][0]))
                con.executemany(f"INSERT INTO {table} VALUES ({marks})", data[table])
        for table in ("drivers", "constructors"):
            for values in data[table].values():
                con.execute(f"INSERT OR REPLACE INTO {table} "
                            f"VALUES ({','.join('?' * len(values))})", values)
        now = int(time.time())
        db.set_meta(con, f"synced:{season}", now)
        db.set_meta(con, f"problems:{season}", json.dumps(problems))
        db.set_meta(con, "last_sync", now)
    for p in problems:
        log.warning("%s data check: %s", season, p)


def race_start(race):
    """Start time in UTC. A race without a published time counts from midnight."""
    clock = (race["time"] or "00:00:00Z").replace("Z", "+00:00")
    return datetime.fromisoformat(f"{race['date']}T{clock}")


def seasons_due(now=None):
    """Seasons that need downloading now."""
    now = now or datetime.now(timezone.utc)
    due = []
    for season in range(config.FIRST_SEASON, now.year + 2):
        synced = db.get_meta(f"synced:{season}")
        if synced is None:
            due.append(season)
            continue
        age = now - datetime.fromtimestamp(int(synced), timezone.utc)
        if season < now.year:
            # Late corrections to last year's results are still possible in January.
            if season == now.year - 1 and age > timedelta(days=7):
                due.append(season)
            continue
        if age > timedelta(hours=1) and db.get_meta(f"problems:{season}") != "[]":
            due.append(season)  # e.g. results are out but standings are not yet
        elif age > timedelta(hours=12) or (age > timedelta(minutes=14) and _awaiting(season, now)):
            due.append(season)
    return due


def _awaiting(season, now):
    """True when a session has recently ended but its result is not stored."""
    have_race = {r["round"] for r in db.rows(
        "SELECT DISTINCT round FROM results WHERE season=? AND kind='race'", (season,))}
    have_quali = {r["round"] for r in db.rows(
        "SELECT DISTINCT round FROM qualifying WHERE season=?", (season,))}
    for race in db.rows("SELECT * FROM races WHERE season=?", (season,)):
        since = now - race_start(race)
        if race["round"] not in have_race and timedelta(hours=1.5) < since < timedelta(days=3):
            return True
        quali = json.loads(race["sessions"]).get("Qualifying")
        if quali and race["round"] not in have_quali:
            since = now - race_start({"date": quali["date"], "time": quali.get("time")})
            if timedelta(hours=1) < since < timedelta(days=3):
                return True
    return False


_lock = threading.Lock()


def sync(force=False):
    """Download whatever is due. Returns the seasons that were updated."""
    with _lock:
        seasons = (range(config.FIRST_SEASON, datetime.now(timezone.utc).year + 2)
                   if force else seasons_due())
        done, client = [], None
        # Newest first, so a new install is useful as early as possible.
        for season in sorted(seasons, reverse=True):
            client = client or Client()
            log.info("Downloading the %s season", season)
            store(season, download(client, season))
            done.append(season)
        return done
