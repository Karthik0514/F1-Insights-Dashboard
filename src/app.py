"""Web application: JSON API plus the static front end."""

import ipaddress
import json
import logging
import mimetypes
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import (admin, auth, config, db, games, insights, media, openf1, predictions, replay,
               strategy, sync, weather)
from .auth import UserError

log = logging.getLogger("f1.app")
_stop = threading.Event()


def _background():
    """Keep data and predictions current for as long as the app runs."""
    while not _stop.is_set():
        wait = 900
        try:
            sync.sync()
        except Exception as exc:
            log.warning("Sync failed, showing stored data: %s", exc)
            wait = 300
        try:
            predictions.refresh()
        except Exception:
            log.exception("Predictions could not be refreshed")
        try:
            games.learn_plans()
        except Exception:
            log.exception("Could not learn from fan strategies")
        try:
            replay.ratings()                    # the first time takes a few seconds
        except Exception:
            log.exception("Could not rate the races")
        _stop.wait(wait)


def _laps():
    """Load practice, lap and telemetry data. The first time takes about an hour."""
    while not _stop.is_set():
        wait = 1800
        try:
            if openf1.update(_stop.is_set):
                predictions.refresh()
        except Exception as exc:
            log.warning("Lap data could not be updated: %s", exc)
        if not db.get_meta("last_sync"):
            wait = 60                       # results come first on a new install
        _stop.wait(wait)


class HideAddress(logging.Filter):
    """Keep the private admin address out of the access log."""

    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            path = re.sub(r"^(/api/admin/|/)[\w-]{43}(?=[/?]|$)", r"\1[hidden]", str(record.args[2]))
            record.args = (*record.args[:2], path, *record.args[3:])
        return True


@asynccontextmanager
async def lifespan(_app):
    db.init()
    _stop.clear()
    logging.getLogger("uvicorn.access").addFilter(HideAddress())
    for work in (_background, _laps) if config.LAP_DATA else (_background,):
        threading.Thread(target=work, daemon=True).start()
    yield
    _stop.set()


app = FastAPI(title="F1 Insights", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)


# ---------------------------------------------------------------- safety net

MAX_BODY = 16 * 1024


class LimitBody:
    """Refuse oversized requests, whether or not they declare their size."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, send)
        chunks, size, more = [], 0, True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            more = message.get("more_body", False)
            if size > MAX_BODY:
                return await JSONResponse({"error": "That request is too large."}, 413)(
                    scope, receive, send)
        body = [{"type": "http.request", "body": b"".join(chunks), "more_body": False}]

        async def replay():
            return body.pop() if body else await receive()
        return await self.app(scope, replay, send)


class LimitRate:
    """Allow each visitor a generous number of API requests per minute, and no more."""

    READS, WRITES = 400, 120

    def __init__(self, app):
        self.app, self.minute, self.seen = app, 0, {}

    @staticmethod
    def visitor(scope):
        host = (scope.get("client") or ("unknown",))[0]
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return host
        # One household or attacker can own a whole IPv6 /64.
        return str(address) if address.version == 4 else int(address) >> 64

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            minute, read = int(time.monotonic() // 60), scope["method"] in ("GET", "HEAD")
            if minute != self.minute:
                self.minute, self.seen = minute, {}
            key = (self.visitor(scope), read)
            self.seen[key] = self.seen.get(key, 0) + 1
            if self.seen[key] > (self.READS if read else self.WRITES):
                return await JSONResponse(
                    {"error": "That is a lot of requests. Wait a minute and try again."}, 429,
                    {"Retry-After": "60"})(scope, receive, send)
        return await self.app(scope, receive, send)


# Pages that can be seen as they were before a race. The games always use real data, but
# the picks page has to respect the spoiler shield.
TIMELESS = re.compile(r"/api/(home|status|(races|standings|drivers|predictions|pitwall)/.+"
                      r"|driver/.+)")


def _moment(as_of, seen):
    """What to hide: (season, round, clock) for db.moment, or None.

    as_of is the race whose morning a time traveler is in. seen is the last race a fan with
    the spoiler shield knows about: everything from the first unseen result on is hidden.
    """
    def race(text):
        found = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
        found = found and db.row("SELECT * FROM races WHERE season=? AND round=?",
                                 (int(found[1]), int(found[2])))
        if not found:
            raise UserError("That race does not exist.", 404)
        return found
    hide = None
    if seen:
        last = race(seen)
        missed = db.row("""SELECT season, round FROM results WHERE kind='race'
                           AND (season, round) > (?, ?) ORDER BY season, round LIMIT 1""",
                        (last["season"], last["round"]))
        hide = missed and (missed["season"], missed["round"], None)
    if as_of:
        chosen = race(as_of)
        clock = sync.race_start(chosen) - timedelta(hours=4)
        there = (chosen["season"], chosen["round"], clock)
        hide = there if not hide or there[:2] <= hide[:2] else (*hide[:2], clock)
    return hide


class Travel:
    """Show one request the data of another day. Nothing is changed or stored."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "GET":
            return await self.app(scope, receive, send)
        headers = {k: v.decode("latin-1") for k, v in scope["headers"]
                   if k in (b"x-as-of", b"x-seen")}
        travels = bool(TIMELESS.fullmatch(scope["path"]))
        as_of, seen = travels and headers.get(b"x-as-of"), headers.get(b"x-seen")
        if not (as_of or seen) or not (travels or scope["path"] == "/api/picks"):
            return await self.app(scope, receive, send)
        try:
            hide = await run_in_threadpool(_moment, as_of, seen)
        except UserError as exc:
            return await JSONResponse({"error": str(exc)}, exc.status)(scope, receive, send)
        token = db.moment.set(hide)
        try:
            return await self.app(scope, receive, send)
        finally:
            db.moment.reset(token)


app.add_middleware(Travel)
app.add_middleware(LimitBody)
app.add_middleware(LimitRate)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        # Browsers always send Origin on these requests; other sites are refused.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "Request refused."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if config.SECURE_COOKIES:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(), payment=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    response.headers["Cache-Control"] = (
        "no-store" if request.url.path.startswith("/api/") else "no-cache")
    return response


@app.exception_handler(UserError)
async def user_error(_request, exc):
    return JSONResponse({"error": str(exc)}, exc.status)


@app.exception_handler(RequestValidationError)
async def bad_input(_request, _exc):
    return JSONResponse({"error": "Some of the information was missing or not valid."}, 422)


@app.exception_handler(OverflowError)
async def absurd_number(_request, _exc):
    return JSONResponse({"error": "There is nothing with that number."}, 404)


@app.exception_handler(Exception)
async def crash(request, exc):
    admin.record_error(request, exc)
    return JSONResponse({"error": "Something went wrong on our side. Try again."}, 500)


def current_user(request: Request):
    return auth.user_for(request.cookies.get(auth.COOKIE))


def signed_in(user=Depends(current_user)):
    if not user:
        raise UserError("Log in to do that.", 401)
    return user


def _with_session(token, body):
    response = JSONResponse(body)
    response.set_cookie(auth.COOKIE, token, max_age=config.SESSION_DAYS * 86400,
                        httponly=True, samesite="lax", secure=config.SECURE_COOKIES)
    return response


# -------------------------------------------------------------------- lookups

def _driver_names():
    return {d["driver_id"]: d for d in db.rows("SELECT * FROM drivers")}


def _team_names():
    return {c["constructor_id"]: c["name"] for c in db.rows("SELECT * FROM constructors")}


def _seasons():
    return [r["season"] for r in db.rows(
        "SELECT DISTINCT season FROM races ORDER BY season DESC")]


def _result_season():
    found = db.row("SELECT MAX(season) AS s FROM results")
    if not found["s"]:
        raise UserError("Race data is being downloaded for the first time. This page "
                        "will open by itself in about a minute.", 503)
    return found["s"]


def _known_season(season):
    if season not in _seasons():
        raise UserError("There is no data for that season.", 404)


def _race(season, round_):
    race = db.row("SELECT * FROM races WHERE season=? AND round=?", (season, round_))
    if not race:
        raise UserError("That race does not exist.", 404)
    return _race_view(race)


def _race_view(race):
    start = sync.race_start(race)
    return {**race, "sessions": json.loads(race["sessions"]), "start": start.isoformat(),
            "started": start <= db.now()}


def _driver_view(driver_id, names, teams, constructor=None):
    d = names.get(driver_id) or {}
    return {"id": driver_id, "code": d.get("code", driver_id[:3].upper()),
            "number": d.get("number"), "first": d.get("given_name", ""),
            "last": d.get("family_name", driver_id), "nationality": d.get("nationality"),
            "team_id": constructor, "team": teams.get(constructor)}


def _driver_teams(season):
    """Each driver's most recent team in a season."""
    return {r["driver_id"]: r["constructor_id"] for r in db.rows(
        "SELECT driver_id, constructor_id FROM results WHERE season=? ORDER BY round",
        (season,))}


def _standings(season, kind):
    table = db.rows("""SELECT entity_id, position, points, wins FROM standings
                       WHERE season=? AND kind=? ORDER BY position IS NULL, position""",
                    (season, kind))
    teams = _team_names()
    if kind == "constructor":
        return [{**r, "team_id": r["entity_id"], "team": teams.get(r["entity_id"])}
                for r in table]
    names, current = _driver_names(), _driver_teams(season)
    return [{**r, "driver": _driver_view(r["entity_id"], names, teams,
                                         current.get(r["entity_id"]))} for r in table]


def _prediction(season, round_):
    found = predictions.get(season, round_)
    if not found:
        return None
    names, teams = _driver_names(), _team_names()
    return {"basis": found["basis"], "weather": found.get("weather"), "drivers": [
        {**d, "driver": _driver_view(d["driver"], names, teams, d["constructor"])}
        for d in found["drivers"]]}


def _weekend(race):
    """Everything about the next race: prediction, forecast and the strategy we would race."""
    prediction = _prediction(race["season"], race["round"])
    sky = prediction and prediction["weather"]
    if not sky and not race["started"]:
        sky = weather.forecast(race)
    plan = strategy.recommend(race["circuit_id"])
    if plan:
        plan = {**plan, "track": race["circuit_name"],
                "rain": strategy.RAIN_RULE if sky and (sky["wet"] >= 0.2 or sky["rain"] >= 30)
                else None}
    return {"race": race, "prediction": prediction, "weather": sky, "strategy": plan}


def _results(season, round_, kind):
    names, teams = _driver_names(), _team_names()
    return [{**r, "driver": _driver_view(r["driver_id"], names, teams, r["constructor_id"])}
            for r in db.rows("""SELECT * FROM results WHERE season=? AND round=? AND kind=?
                                ORDER BY position""", (season, round_, kind))]


# ----------------------------------------------------------------- public data

def _champion():
    """The driver who won the newest season that has been run to the end."""
    found = db.row("""SELECT season FROM races LEFT JOIN
        (SELECT DISTINCT season, round, 1 AS held FROM results WHERE kind='race')
        USING (season, round) GROUP BY season HAVING COUNT(held) = COUNT(*)
        ORDER BY season DESC LIMIT 1""")
    table = _standings(found["season"], "driver") if found else []
    if not table or table[0]["position"] != 1:
        return None
    second = table[1] if len(table) > 1 else None
    return {"season": found["season"], **table[0],
            "second": second and {"last": second["driver"]["last"],
                                  "behind": table[0]["points"] - second["points"]}}


@app.get("/api/home")
def home(user=Depends(current_user)):
    season = _result_season()
    last = db.row("""SELECT * FROM races WHERE (season, round) = (
                     SELECT season, round FROM results WHERE kind='race'
                     ORDER BY season DESC, round DESC LIMIT 1)""")
    upcoming = predictions.next_race()
    done = db.row("SELECT COUNT(DISTINCT round) AS n FROM results WHERE season=? "
                  "AND kind='race'", (season,))["n"]
    total = db.row("SELECT COUNT(*) AS n FROM races WHERE season=?", (season,))["n"]
    drivers = _standings(season, "driver")
    followed = []
    if user:
        ids = _follow_ids(user["id"])
        table = {d["entity_id"]: d for d in drivers}
        names, teams = _driver_names(), _team_names()
        for driver_id in sorted(ids, key=lambda i: (i != user["favorite_driver"],
                                                    table.get(i, {}).get("position") or 99)):
            recent = db.rows("""SELECT r.season, r.round, r.position, r.position_text, r.grid,
                r.points, races.name FROM results r JOIN races USING (season, round)
                WHERE driver_id=? AND kind='race' ORDER BY season DESC, round DESC LIMIT 5""",
                             (driver_id,))
            followed.append({"driver": table[driver_id]["driver"] if driver_id in table
                             else _driver_view(driver_id, names, teams),
                             "standing": table.get(driver_id), "recent": recent})
    return {
        "season": season, "races_done": done, "races_total": total, "champion": _champion(),
        "finished": done == total and total > 0,
        "last": {"race": _race_view(last),
                 "podium": _results(last["season"], last["round"], "race")[:3]} if last else None,
        "next": _weekend(_race_view(upcoming)) if upcoming else None,
        "drivers": drivers[:5], "constructors": _standings(season, "constructor")[:5],
        "record": predictions.record(season)["summary"], "followed": followed}


def _latest_result():
    """The newest races with a result, so that the shield knows what to hide. No outcomes."""
    token = db.moment.set(None)
    try:
        return db.rows("""SELECT DISTINCT season, round, races.name FROM results
            JOIN races USING (season, round) WHERE kind='race'
            ORDER BY season DESC, round DESC LIMIT 2""")
    finally:
        db.moment.reset(token)


@app.get("/api/status")
def status(page: str = "", user=Depends(current_user)):
    if page:
        admin.count_visit(page, user)
    problems = sum(len(json.loads(r["value"])) for r in db.rows(
        "SELECT value FROM meta WHERE key LIKE 'problems:%'"))
    updated = db.get_meta("last_sync")
    leader = db.row("""SELECT r.constructor_id AS team FROM standings s JOIN results r
        ON r.driver_id = s.entity_id AND r.season = s.season WHERE s.kind='driver'
        AND s.position = 1 ORDER BY s.season DESC, r.round DESC LIMIT 1""")
    hidden = db.moment.get()
    return {"hidden": hidden and _race(*hidden[:2]), "latest": _latest_result(),
            "media": media.manifest(), "leader_team": leader and leader["team"],
            "updated": int(updated) if updated else None, "problems": problems,
            "seasons": _seasons(), "first_predicted": predictions.FIRST_PREDICTED_SEASON}


@app.get("/api/races/{season}")
def races(season: int):
    _known_season(season)
    names, teams = _driver_names(), _team_names()
    winners = {r["round"]: _driver_view(r["driver_id"], names, teams, r["constructor_id"])
               for r in db.rows("SELECT * FROM results WHERE season=? AND kind='race' "
                                "AND position=1", (season,))}
    return {"season": season, "races": [
        {**_race_view(r), "winner": winners.get(r["round"])}
        for r in db.rows("SELECT * FROM races WHERE season=? ORDER BY round", (season,))]}


def _strategies(season, round_, names, teams):
    """The tires and stops every team really used."""
    data = insights.race(season, round_)
    if not data:
        return {"laps": 0, "rows": []}
    return {"laps": data["laps"], "rows": [
        {"driver": _driver_view(r["driver_id"], names, teams, r["constructor_id"]),
         "place": r["position"] if r["position_text"].isdigit() else "DNF",
         "stints": data["cars"][r["driver_id"]]["stints"],
         "stops": data["cars"][r["driver_id"]]["stops"]}
        for r in db.rows("""SELECT * FROM results WHERE season=? AND round=? AND kind='race'
                            ORDER BY position""", (season, round_))
        if r["driver_id"] in data["cars"]]}


@app.get("/api/races/{season}/{round_}")
def race_detail(season: int, round_: int):
    race = _race(season, round_)
    names, teams = _driver_names(), _team_names()
    found, misses = predictions.get(season, round_), []
    entries = db.rows("""SELECT * FROM results WHERE season=? AND round=? AND kind='race'
                         AND position_text != 'W'""", (season, round_))
    if found and entries:
        team = {e["driver_id"]: e["constructor_id"] for e in entries}
        misses = [{**m, "driver": _driver_view(m["driver"], names, teams, team[m["driver"]])}
                  for m in insights.review(season, round_,
                                           [d["driver"] for d in found["drivers"]], entries)]
    quali = [{**r, "driver": _driver_view(r["driver_id"], names, teams, r["constructor_id"])}
             for r in db.rows("SELECT * FROM qualifying WHERE season=? AND round=? "
                              "ORDER BY position", (season, round_))]
    return {"race": race, "results": _results(season, round_, "race"),
            "sprint": _results(season, round_, "sprint"), "qualifying": quali,
            "prediction": _prediction(season, round_), "misses": misses,
            "strategies": _strategies(season, round_, names, teams)}


@app.get("/api/standings/{season}")
def standings(season: int):
    _known_season(season)
    drivers = _standings(season, "driver")
    rounds = [r["round"] for r in db.rows(
        "SELECT DISTINCT round FROM results WHERE season=? AND kind='race' ORDER BY round",
        (season,))]
    earned = {(r["driver_id"], r["round"]): r["points"] for r in db.rows(
        "SELECT driver_id, round, SUM(points) AS points FROM results WHERE season=? "
        "GROUP BY driver_id, round", (season,))}
    chart = []
    for d in drivers[:3]:
        total, line = 0, []
        for rnd in rounds:
            total += earned.get((d["entity_id"], rnd), 0)
            line.append(total)
        chart.append({"driver": d["driver"], "points": line})
    names = {r["round"]: r["name"] for r in db.rows(
        "SELECT round, name FROM races WHERE season=?", (season,))}
    return {"season": season, "drivers": drivers,
            "constructors": _standings(season, "constructor"),
            "chart": {"rounds": [{"round": r, "name": names.get(r, "")} for r in rounds],
                      "series": chart}}


@app.get("/api/drivers/{season}")
def drivers(season: int):
    _known_season(season)
    return {"season": season, "drivers": _standings(season, "driver")}


@app.get("/api/driver/{driver_id}")
def driver(driver_id: str):
    d = db.row("SELECT * FROM drivers WHERE driver_id=?", (driver_id,))
    if not d:
        raise UserError("That driver was not found.", 404)
    history = db.rows("""SELECT r.season, r.round, r.kind, r.grid, r.position, r.position_text,
        r.points, r.status, r.constructor_id, races.name FROM results r
        JOIN races USING (season, round) WHERE driver_id=? ORDER BY season, round, kind""",
                      (driver_id,))
    places = {r["season"]: r for r in db.rows(
        "SELECT * FROM standings WHERE kind='driver' AND entity_id=?", (driver_id,))}
    teams = _team_names()
    seasons = []
    for season in sorted({r["season"] for r in history}, reverse=True):
        rows = [r for r in history if r["season"] == season]
        started = [r for r in rows if r["kind"] == "race" and r["position_text"] != "W"]
        used = list(dict.fromkeys(teams.get(r["constructor_id"]) for r in rows))
        seasons.append({
            "season": season, "teams": used, "starts": len(started),
            "wins": sum(r["position"] == 1 for r in started),
            "podiums": sum(r["position"] <= 3 for r in started),
            "poles": sum(r["grid"] == 1 for r in started),
            "points": places.get(season, {}).get("points", 0),
            "place": places.get(season, {}).get("position"),
            "races": [r for r in rows if r["kind"] == "race"]})
    latest = history[-1]["constructor_id"] if history else None
    return {"driver": {**_driver_view(driver_id, _driver_names(), teams, latest),
                       "dob": d["dob"]}, "seasons": seasons,
            "since": config.FIRST_SEASON}


@app.get("/api/driver/{driver_id}/strategy/{season}")
def driver_strategy(driver_id: str, season: int):
    _require_driver(driver_id)
    return {"season": season, "first_season": openf1.FIRST_SEASON,
            **insights.strategy(driver_id, season)}


@app.get("/api/driver/{driver_id}/telemetry")
def driver_telemetry(driver_id: str, round: int | None = None, vs: str | None = None):
    _require_driver(driver_id)
    found = insights.telemetry(driver_id, round, vs)
    if not found:
        return {"lap": None}
    names, teams = _driver_names(), _team_names()
    current = _driver_teams(found["season"])

    def view(i):
        return i and _driver_view(i, names, teams, current.get(i))
    return {**found, "against": view(found["against"]), "fastest": view(found["fastest"]),
            "drivers": [view(i) for i in found["drivers"]]}


@app.get("/api/predictions/{season}")
def prediction_record(season: int):
    _known_season(season)
    found = predictions.record(season)
    names, teams = _driver_names(), _team_names()
    for r in found["races"]:
        r["pick"] = _driver_view(r["pick"], names, teams)
        r["winner"] = _driver_view(r["winner"], names, teams)
    upcoming = predictions.next_race()
    return {"season": season, **found, "overall": predictions.record()["summary"],
            "learning": predictions.health(),
            "next": {"race": _race_view(upcoming),
                     "prediction": _prediction(upcoming["season"], upcoming["round"])}
            if upcoming else None}


@app.get("/api/ai")
def our_ai():
    """What the AI does, what it looks at and how well it has done, for the "Our AI" page."""
    names, teams = _driver_names(), _team_names()
    rain = predictions.rain_report()
    if rain:
        rain["best"] = [{**b, "driver": _driver_view(b["driver"], names, teams)}
                        for b in rain["best"]]
    record = predictions.record()
    upcoming = predictions.next_race()
    return {"record": record["summary"], "predicted": len(record["races"]),
            "called": sum(r["hit"] for r in record["races"]),
            "podiums": sum(r["podium_hits"] for r in record["races"]),
            "learning": predictions.health(), "rain": rain,
            "strategy": {"tracks": len(strategy.TRACKS), "races": strategy.DATA["races"],
                         "laps": strategy.DATA["laps"],
                         "safety_car_stop": strategy.DATA["safety_car_stop"]},
            "next": _weekend(_race_view(upcoming)) if upcoming else None}


# --------------------------------------------------------------------- replays

@app.get("/api/pitwall/{season}")
def pit_wall(season: int):
    _known_season(season)
    found, teams = replay.pit_wall(season), _team_names()
    return {"season": season, "first_season": openf1.FIRST_SEASON, "races": found["races"],
            "teams": [{**t, "team": teams.get(t["team_id"])} for t in found["teams"]]}


@app.get("/api/relive/{season}")
def relive(season: int):
    """Races that can be replayed, with a rating that gives nothing away."""
    _known_season(season)
    rated = replay.ratings()
    held = {r["round"] for r in db.rows(
        "SELECT DISTINCT round FROM results WHERE season=? AND kind='race'", (season,))}
    stored = {r["round"] for r in db.rows("""SELECT round FROM lap_sessions JOIN race_events
        USING (season, round) WHERE season=? AND name='Race'""", (season,))}
    return {"season": season, "first_season": openf1.FIRST_SEASON, "races": [
        {"season": season, "round": r["round"], "name": r["name"], "circuit_id": r["circuit_id"],
         "locality": r["locality"], "date": r["date"], "replay": r["round"] in stored,
         "action": rated.get((season, r["round"]))}
        for r in db.rows("SELECT * FROM races WHERE season=? ORDER BY round", (season,))
        if r["round"] in held]}


@app.get("/api/replay/{season}/{round_}")
def race_replay(season: int, round_: int):
    race = _race(season, round_)
    names, teams = _driver_names(), _team_names()
    team = {r["driver_id"]: r["constructor_id"] for r in db.rows(
        "SELECT * FROM results WHERE season=? AND round=? AND kind='race'", (season, round_))}
    found = replay.replay(season, round_, lambda d: (names.get(d) or {}).get("family_name", d))
    if not found:
        raise UserError("There is no replay of this race. They start in 2023, and new races "
                        "are ready about an hour after the finish.", 404)
    for d in found["drivers"]:
        d["driver"] = _driver_view(d["id"], names, teams, team[d["id"]])
    following = db.row("SELECT season, round, name FROM races WHERE season=? AND round=?",
                       (season, round_ + 1))
    return {"race": race, "action": replay.ratings().get((season, round_)), "next": following,
            **found}


@app.get("/api/whatif/{season}/{round_}")
def what_if_info(season: int, round_: int):
    race = _race(season, round_)
    found = replay.what_if_info(season, round_, race["circuit_id"])
    names, teams, current = _driver_names(), _team_names(), _driver_teams(season)
    for d in found.get("drivers", []):
        d["driver"] = _driver_view(d["id"], names, teams, current.get(d["id"]))
    return {"race": race, **found}


class Grid(BaseModel):
    order: list[str]


@app.get("/api/lineup")
def lineup():
    names, teams = _driver_names(), _team_names()
    return {"season": _result_season(), "drivers": [
        _driver_view(e["driver"], names, teams, e["constructor"])
        for e in predictions.lineup()]}


@app.post("/api/simulate")
def simulate(grid: Grid):
    try:
        result = predictions.simulate(grid.order)
    except ValueError as exc:
        raise UserError(str(exc)) from None
    names, teams = _driver_names(), _team_names()
    return {"drivers": [{**d, "driver": _driver_view(d["driver"], names, teams,
                                                      d["constructor"])} for d in result]}


# -------------------------------------------------------------------- accounts

class SignUp(BaseModel):
    email: str
    name: str
    password: str


class LogIn(BaseModel):
    email: str
    password: str


class Reset(BaseModel):
    email: str
    code: str
    password: str


class PasswordChange(BaseModel):
    current: str
    password: str


class Confirm(BaseModel):
    password: str


def _ip(request):
    return request.client.host if request.client else "unknown"


@app.post("/api/signup")
def signup(body: SignUp, request: Request):
    token, code = auth.sign_up(body.email, body.name, body.password, _ip(request))
    return _with_session(token, {"recovery_code": code})


@app.post("/api/login")
def login(body: LogIn, request: Request):
    return _with_session(auth.log_in(body.email, body.password, _ip(request)), {"ok": True})


@app.post("/api/reset")
def reset(body: Reset, request: Request):
    token, code = auth.reset_password(body.email, body.code, body.password, _ip(request))
    return _with_session(token, {"recovery_code": code})


@app.post("/api/logout")
def logout(request: Request):
    auth.log_out(request.cookies.get(auth.COOKIE))
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE)
    return response


@app.post("/api/password")
def password(body: PasswordChange, user=Depends(signed_in)):
    return _with_session(auth.change_password(user, body.current, body.password), {"ok": True})


@app.post("/api/delete-account")
def delete_account(body: Confirm, user=Depends(signed_in)):
    auth.delete_account(user, body.password)
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE)
    return response


def _follow_ids(user_id):
    return [r["driver_id"] for r in db.rows(
        "SELECT driver_id FROM follows WHERE user_id=?", (user_id,))]


def _me(user_id):
    user = db.row("SELECT * FROM users WHERE id=?", (user_id,))
    team = db.row("""SELECT constructor_id AS team FROM results WHERE driver_id = ?
                     ORDER BY season DESC, round DESC LIMIT 1""", (user["favorite_driver"],))
    return {"user": {"name": user["name"], "email": user["email"], "team": team and team["team"],
                     "favorite": user["favorite_driver"], "follows": _follow_ids(user_id)}}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return _me(user["id"]) if user else {"user": None}


def _require_driver(driver_id):
    if not db.row("SELECT 1 FROM drivers WHERE driver_id=?", (driver_id,)):
        raise UserError("That driver was not found.", 404)


@app.put("/api/follow/{driver_id}")
def follow(driver_id: str, user=Depends(signed_in)):
    _require_driver(driver_id)
    with db.connect() as con:
        con.execute("INSERT OR IGNORE INTO follows VALUES (?,?)", (user["id"], driver_id))
    return _me(user["id"])


@app.delete("/api/follow/{driver_id}")
def unfollow(driver_id: str, user=Depends(signed_in)):
    with db.connect() as con:
        con.execute("DELETE FROM follows WHERE user_id=? AND driver_id=?",
                    (user["id"], driver_id))
        con.execute("UPDATE users SET favorite_driver=NULL WHERE id=? AND favorite_driver=?",
                    (user["id"], driver_id))
    return _me(user["id"])


@app.put("/api/favorite/{driver_id}")
def favorite(driver_id: str, user=Depends(signed_in)):
    _require_driver(driver_id)
    with db.connect() as con:
        con.execute("INSERT OR IGNORE INTO follows VALUES (?,?)", (user["id"], driver_id))
        con.execute("UPDATE users SET favorite_driver=? WHERE id=?", (driver_id, user["id"]))
    return _me(user["id"])


# ----------------------------------------------------------------------- picks

class Pick(BaseModel):
    p1: str
    p2: str
    p3: str


def _podiums(season):
    out = {}
    for r in db.rows("SELECT round, driver_id FROM results WHERE season=? AND kind='race' "
                     "AND position<=3 ORDER BY round, position", (season,)):
        out.setdefault(r["round"], []).append(r["driver_id"])
    return out


def _pick_options(season):
    """Drivers entered this season, or the latest line-up before entries are known."""
    ids = [r["driver_id"] for r in db.rows(
        "SELECT driver_id FROM season_drivers WHERE season=?", (season,))]
    names, teams, current = _driver_names(), _team_names(), _driver_teams(season)
    if len(ids) < 3:
        return [_driver_view(e["driver"], names, teams, e["constructor"])
                for e in predictions.lineup()]
    return sorted((_driver_view(i, names, teams, current.get(i)) for i in ids),
                  key=lambda d: d["last"])


@app.get("/api/picks")
def picks(user=Depends(current_user)):
    season = _result_season()
    upcoming = predictions.next_race()
    if upcoming:
        season = upcoming["season"]
    podiums = _podiums(season)
    names, teams = _driver_names(), _team_names()
    board, mine, races_by_round = {}, [], {
        r["round"]: r["name"] for r in db.rows("SELECT * FROM races WHERE season=?", (season,))}
    for p in db.rows("SELECT picks.*, users.name FROM picks JOIN users ON users.id=user_id "
                     "WHERE season=? ORDER BY round DESC", (season,)):
        chosen = [p["p1"], p["p2"], p["p3"]]
        podium = podiums.get(p["round"])
        score = games.pick_points(chosen, podium) if podium else None
        if score is not None:
            entry = board.setdefault(p["name"], {"name": p["name"], "points": 0, "races": 0})
            entry["points"] += score
            entry["races"] += 1
        if user and p["user_id"] == user["id"]:
            mine.append({"round": p["round"], "race": races_by_round.get(p["round"], ""),
                         "picks": [_driver_view(d, names, teams) for d in chosen],
                         "points": score})
    model = {"points": 0, "races": 0}
    for rnd, podium in podiums.items():
        found = predictions.get(season, rnd)
        if found:
            model["points"] += games.pick_points([d["driver"] for d in found["drivers"][:3]], podium)
            model["races"] += 1
    ranked = sorted(board.values(), key=lambda b: (-b["points"], b["races"], b["name"].lower()))
    for b in ranked:
        b["rank"] = 1 + sum(o["points"] > b["points"] for o in ranked)
    return {"season": season, "next": _race_view(upcoming) if upcoming else None,
            "options": _pick_options(season) if upcoming else [], "mine": mine,
            "leaderboard": ranked[:100], "model": model}


@app.put("/api/picks/{season}/{round_}")
def save_pick(season: int, round_: int, body: Pick, user=Depends(signed_in)):
    if _race(season, round_)["started"]:
        raise UserError("Picks are closed. The race has started.", 409)
    upcoming = predictions.next_race()
    if not upcoming or (upcoming["season"], upcoming["round"]) != (season, round_):
        raise UserError("Picks are only open for the next race.", 409)
    chosen = [body.p1, body.p2, body.p3]
    if len(set(chosen)) != 3:
        raise UserError("Choose three different drivers.")
    if not set(chosen) <= {d["id"] for d in _pick_options(season)}:
        raise UserError("One of those drivers is not in this race.")
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO picks VALUES (?,?,?,?,?,?,?)",
                    (user["id"], season, round_, *chosen, int(time.time())))
    return {"ok": True}


# ------------------------------------------------------------------ strategy

class Stop(BaseModel):
    lap: int
    tire: str


class Plan(BaseModel):
    start: str
    stops: list[Stop]


class QuickRace(BaseModel):
    track: str
    plan: Plan


class WhatIf(BaseModel):
    driver: str
    plan: Plan


@app.post("/api/whatif/{season}/{round_}")
def what_if(season: int, round_: int, body: WhatIf):
    race = _race(season, round_)
    try:
        found = replay.what_if(season, round_, race["circuit_id"], body.driver,
                               body.plan.model_dump())
    except ValueError as exc:
        raise UserError(str(exc)) from None
    names, teams, current = _driver_names(), _team_names(), _driver_teams(season)
    for r in found["rivals"]:
        r["driver"] = _driver_view(r["id"], names, teams, current.get(r["id"]))
    return found


class Duel(WhatIf):
    rival: str


@app.post("/api/duel/{season}/{round_}")
def duel(season: int, round_: int, body: Duel):
    race = _race(season, round_)
    try:
        return replay.duel(season, round_, race["circuit_id"], body.driver, body.rival,
                           body.plan.model_dump())
    except ValueError as exc:
        raise UserError(str(exc)) from None


def _track_names():
    return {r["circuit_id"]: r for r in db.rows(
        "SELECT circuit_id, circuit_name, country, locality FROM races ORDER BY season")}


def _plan(track, plan):
    try:
        return strategy.validate(track, plan.model_dump())
    except ValueError as exc:
        raise UserError(str(exc)) from None


@app.get("/api/strategy")
def strategy_home(user=Depends(current_user)):
    names = _track_names()
    tracks = [{"id": k, **t, "name": names[k]["circuit_name"], "country": names[k]["country"]}
              for k, t in strategy.TRACKS.items() if k in names]
    return {"tracks": sorted(tracks, key=lambda t: t["name"]),
            "max_stops": strategy.MAX_STOPS, "cliff": strategy.CLIFF,
            "playbook": {r["track"]: {"plan": json.loads(r["plan"]), "beats": r["beats"],
                                      "tried": r["tried"], "proven": bool(r["proven"])}
                         for r in db.rows("SELECT * FROM learned_plans")},
            "based_on": {"laps": strategy.DATA["laps"], "races": strategy.DATA["races"]},
            "daily": games.daily(user)}


@app.post("/api/strategy/race")
def quick_race(body: QuickRace, user=Depends(current_user)):
    return games.quick_race(body.track, _plan(body.track, body.plan), user)


@app.put("/api/strategy/daily")
def enter_daily(body: Plan, user=Depends(signed_in)):
    day = games.today()
    track = games.daily_track(day)
    games.enter_daily(user, day, track, _plan(track, body))
    return {"ok": True}


@app.get("/api/strategy/daily/{day}")
def daily_replay(day: str):
    return games.replay(day)


# -------------------------------------------------------- rewind and leaderboards

def _rewind_view(user):
    day = games.today()
    season, round_ = games.rewind_race(day)
    names, teams = _driver_names(), _team_names()
    entries = sorted(_results(season, round_, "race"), key=lambda r: (r["grid"] or 99))
    race = _race(season, round_)
    played = user and db.row("SELECT * FROM rewinds WHERE user_id=? AND day=?",
                             (user["id"], day))
    out = {"day": day, "closes": games.closes(day), "circuit_id": race["circuit_id"],
           "grid": [{**r["driver"], "grid": r["grid"]} for r in entries
                    if r["position_text"] != "W"], "played": None}
    if played:
        model = predictions.get(season, round_)["drivers"][:3]
        team = {r["driver_id"]: r["constructor_id"] for r in entries}
        out["played"] = {
            "race": race, "points": played["points"], "model_points": played["model_points"],
            "picks": [_driver_view(played[p], names, teams, team.get(played[p])) for p in ("p1", "p2", "p3")],
            "podium": [r["driver"] for r in _results(season, round_, "race")[:3]],
            "model": [_driver_view(d["driver"], names, teams, d["constructor"]) for d in model]}
    return out


@app.get("/api/rewind")
def rewind(user=Depends(current_user)):
    _result_season()
    return _rewind_view(user)


@app.put("/api/rewind")
def play_rewind(body: Pick, user=Depends(signed_in)):
    day = games.today()
    season, round_ = games.rewind_race(day)
    games.play_rewind(user, day, season, round_, [body.p1, body.p2, body.p3],
                      {r["driver_id"] for r in _results(season, round_, "race")})
    return _rewind_view(user)


@app.get("/api/leaderboards")
def leaderboards():
    return {"month": games.today()[:7], "strategy": games.strategy_board(),
            "rewind": games.rewind_board()}


# ----------------------------------------------------------------------- admin

def private(secret: str):
    admin.require_address(secret)


def owner(secret: str, request: Request):
    admin.require_address(secret)
    if not admin.signed_in(request.cookies.get(admin.COOKIE)):
        raise UserError("Log in to do that.", 401)


def _admin_session(secret, token):
    response = JSONResponse({"ok": True})
    # The cookie is only ever sent to this private address.
    response.set_cookie(admin.COOKIE, token, max_age=admin.SESSION_HOURS * 3600,
                        path=f"/api/admin/{secret}", httponly=True, samesite="strict",
                        secure=config.SECURE_COOKIES)
    return response


@app.get("/api/admin/{secret}/state", dependencies=[Depends(private)])
def admin_state(request: Request):
    return {"setup": admin.needs_setup(),
            "signed_in": admin.signed_in(request.cookies.get(admin.COOKIE))}


@app.post("/api/admin/{secret}/setup", dependencies=[Depends(private)])
def admin_setup(secret: str, body: Confirm):
    return _admin_session(secret, admin.set_password(body.password))


@app.post("/api/admin/{secret}/login", dependencies=[Depends(private)])
def admin_login(secret: str, body: Confirm, request: Request):
    return _admin_session(secret, admin.log_in(body.password, _ip(request)))


@app.post("/api/admin/{secret}/password", dependencies=[Depends(owner)])
def admin_password(secret: str, body: PasswordChange, request: Request):
    return _admin_session(secret, admin.change_password(body.current, body.password, _ip(request)))


@app.post("/api/admin/{secret}/logout", dependencies=[Depends(owner)])
def admin_logout(request: Request):
    admin.log_out(request.cookies.get(admin.COOKIE))
    return {"ok": True}


@app.get("/api/admin/{secret}/dashboard", dependencies=[Depends(owner)])
def admin_dashboard():
    return admin.dashboard()


# ------------------------------------------------------------------- front end

@app.get("/api/{path:path}")
def unknown_api(path: str):
    raise UserError("Not found.", 404)


@app.get("/media/{kind}/{name}")
def media_file(kind: str, name: str):
    path = media.find(kind, name)
    if not path:
        return Response(status_code=404)
    return FileResponse(path, media_type=media.TYPES[path.suffix.lower()])


mimetypes.add_type("text/javascript", ".js")      # Windows settings can override this
app.mount("/static", StaticFiles(directory=config.WEB_DIR), name="static")


@app.get("/{path:path}")
def page(path: str):
    if "." in path.rsplit("/", 1)[-1]:
        return Response(status_code=404)
    if admin.is_address(path):
        return FileResponse(config.WEB_DIR / "admin.html", headers={"X-Robots-Tag": "noindex"})
    return FileResponse(config.WEB_DIR / "index.html")
