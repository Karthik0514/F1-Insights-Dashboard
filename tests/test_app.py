"""Tests run offline against a small made-up season in a temporary database."""

import json
import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src import app as web
from src import auth, config, db, games, predictions, strategy, sync
from src.ml.race_predictor import RacePredictor, finish_chances

DRIVERS = [f"d{i}" for i in range(10)]
PTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]


def season(year, done, total, first_date):
    """A season in which lower-numbered drivers tend to be faster."""
    rng = random.Random(year)
    data = {"races": [], "results": [], "qualifying": [], "standings": [],
            "season_drivers": [(year, d) for d in DRIVERS] if total else [],
            "drivers": {d: (d, d.upper(), str(i), "Test", f"Driver{i}", "X", "2000-01-01")
                        for i, d in enumerate(DRIVERS)},
            "constructors": {f"t{i}": (f"t{i}", f"Team {i}", "X") for i in range(5)}}
    points, wins = dict.fromkeys(DRIVERS, 0), dict.fromkeys(DRIVERS, 0)
    for rnd in range(1, total + 1):
        date = (first_date + timedelta(days=7 * (rnd - 1))).strftime("%Y-%m-%d")
        data["races"].append((year, rnd, f"Race {rnd}", "c", "C", "L", "N", date,
                              "12:00:00Z", "{}", None, None))
        if rnd > done:
            continue
        grid = sorted(DRIVERS, key=lambda d: int(d[1]) + rng.gauss(0, 2))
        order = sorted(DRIVERS, key=lambda d: grid.index(d) + rng.gauss(0, 2))
        for pos, d in enumerate(order, 1):
            points[d] += PTS[pos - 1]
            wins[d] += pos == 1
            data["results"].append((year, rnd, "race", d, f"t{int(d[1]) // 2}", "1",
                                    grid.index(d) + 1, pos, str(pos), PTS[pos - 1], 50,
                                    "Finished", None, pos))
    if done:
        for pos, d in enumerate(sorted(DRIVERS, key=lambda d: -points[d]), 1):
            data["standings"].append((year, "driver", d, pos, points[d], wins[d]))
    return data


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(web, "_background", lambda: None)
    monkeypatch.setattr(web, "_laps", lambda: None)
    monkeypatch.setattr(auth, "attempts", auth.Throttle(10, 900))
    monkeypatch.setattr(auth, "account_attempts", auth.Throttle(100, 900))
    monkeypatch.setattr(auth, "signups", auth.Throttle(20, 900))
    # All tests come from one address, so together they would hit the request limits.
    monkeypatch.setattr(web.LimitRate, "READS", 10 ** 6)
    monkeypatch.setattr(web.LimitRate, "WRITES", 10 ** 6)
    predictions._latest.clear()
    db.init()
    now = datetime.now(timezone.utc)
    sync.store(2024, season(2024, 12, 12, datetime(2024, 3, 1)))
    # Four races done, the fifth is two days from now.
    sync.store(now.year, season(now.year, 4, 6, now + timedelta(days=2 - 28)))
    predictions.refresh()
    with TestClient(web.app) as c:
        c.year = now.year
        yield c


def join(c, name="Ann", email="ann@example.com", password="correct horse"):
    r = c.post("/api/signup", json={"email": email, "name": name, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["recovery_code"]


# ---------------------------------------------------------------------- model

def test_chances_are_coherent():
    win, podium = finish_chances(np.random.default_rng(1).normal(size=20))
    assert win.sum() == pytest.approx(1) and podium.sum() == pytest.approx(3)
    assert (podium >= win).all() and (podium <= 1).all()
    assert (np.argsort(win) == np.argsort(podium)).all()


def test_chances_match_simulation():
    score = np.array([2.0, 1.0, 0.5, 0.0, -1.0])
    rng = np.random.default_rng(0)
    order = np.argsort(-(score + rng.gumbel(size=(200_000, 5))), axis=1)
    simulated = [(order[:, :3] == i).any(axis=1).mean() for i in range(5)]
    assert finish_chances(score)[1] == pytest.approx(simulated, abs=0.005)


def test_model_refuses_to_predict_a_race_it_has_seen(client):
    races = predictions.load_races()
    model = RacePredictor().train(races)
    last = races[-1]
    with pytest.raises(ValueError, match="trained on the race"):
        model.predict(last["entries"], (last["year"], last["round"]))


def test_later_results_do_not_change_a_past_prediction(client):
    key = (2024, 12)
    before = predictions.get(*key)
    with db.connect() as con:
        con.execute("UPDATE results SET position = 11 - position WHERE season=2024 AND round=12")
    predictions.refresh()
    assert predictions.get(*key) == before


def test_pit_lane_starters_go_to_the_back():
    entries = [{"grid": 0}, {"grid": 2}, {"grid": 1}, {"grid": 0}]
    assert list(RacePredictor.grid_order(entries)) == [3, 2, 1, 4]


def test_grid_matters_and_order_matches_chances(client):
    base = client.post("/api/simulate", json={"order": DRIVERS}).json()["drivers"]
    flipped = client.post("/api/simulate", json={"order": DRIVERS[::-1]}).json()["drivers"]
    win = lambda rows, d: next(r["win"] for r in rows if r["driver"]["id"] == d)
    assert win(base, "d0") > win(flipped, "d0")
    assert [r["win"] for r in base] == sorted((r["win"] for r in base), reverse=True)


@pytest.mark.parametrize("order", [[], DRIVERS[:-1], DRIVERS[:-1] + ["d0"], ["x"] * 10])
def test_simulator_rejects_bad_grids(client, order):
    assert client.post("/api/simulate", json={"order": order}).status_code == 400


# ----------------------------------------------------------------------- data

def test_check_finds_discrepancies():
    data = season(2024, 3, 3, datetime(2024, 3, 1))
    assert sync.check(data) == []
    data["standings"][0] = (*data["standings"][0][:4], 999, 9)
    assert len(sync.check(data)) == 2
    data["results"].pop()
    assert any("positions" in p or "points" in p for p in sync.check(data))


def test_incomplete_download_is_refused(monkeypatch):
    api = sync.Client()
    monkeypatch.setattr(api, "get", lambda path, offset=0: {
        "total": "3", "RaceTable": {"Races": [{"Results": [1, 2]}]}})
    with pytest.raises(sync.SyncError):
        api.races("x", "Results")


def test_past_race_without_result_triggers_a_sync(client):
    now = datetime.now(timezone.utc)
    with db.connect() as con:
        for year in range(config.FIRST_SEASON, now.year + 2):
            db.set_meta(con, f"synced:{year}", int(now.timestamp()) - 1800)
            db.set_meta(con, f"problems:{year}", "[]")
    assert sync.seasons_due(now) == []
    after_race = now + timedelta(days=2)
    with db.connect() as con:
        db.set_meta(con, f"synced:{now.year}", int(after_race.timestamp()) + 86400 - 1800)
    assert now.year in sync.seasons_due(after_race + timedelta(days=1))


def test_public_pages(client):
    y = client.year
    for path in ("home", "status", "races/2024", "races/2024/1", f"races/{y}/5", "standings/2024",
                 "drivers/2024", "driver/d1", "predictions/2024", "lineup", "picks", "me"):
        assert client.get(f"/api/{path}").status_code == 200, path
    for path in ("races/1950", "races/2024/99", "driver/nobody", "nonsense"):
        assert client.get(f"/api/{path}").status_code == 404, path
    assert client.get("/api/races/abc").status_code == 422
    assert "F1 Insights" in client.get("/driver/d1").text
    assert client.get("/static/../app.py").status_code == 404


def test_home_shows_next_race_with_prediction(client):
    d = client.get("/api/home").json()
    assert d["next"]["race"]["round"] == 5 and not d["finished"]
    assert d["next"]["prediction"]["basis"] == "form"


def test_empty_database_says_so(client):
    with db.connect() as con:
        for t in ("races", "results", "standings", "predictions"):
            con.execute(f"DELETE FROM {t}")
    r = client.get("/api/home")
    assert r.status_code == 503 and "downloaded" in r.json()["error"]


# ------------------------------------------------------------------- accounts

def test_account_lifecycle(client):
    code = join(client)
    assert client.get("/api/me").json()["user"]["name"] == "Ann"
    client.post("/api/logout")
    assert client.get("/api/me").json()["user"] is None
    bad = client.post("/api/login", json={"email": "ann@example.com", "password": "wrong"})
    nobody = client.post("/api/login", json={"email": "no@example.com", "password": "wrong"})
    assert bad.status_code == nobody.status_code == 401 and bad.json() == nobody.json()
    assert client.post("/api/login", json={"email": "ANN@example.com",
                                           "password": "correct horse"}).status_code == 200
    body = {"email": "ann@example.com", "code": code.lower(), "password": "a new password"}
    assert client.post("/api/reset", json=body).status_code == 200
    assert client.post("/api/reset", json=body).status_code == 401   # codes work once
    assert client.post("/api/delete-account", json={"password": "nope"}).status_code == 403
    assert client.post("/api/delete-account", json={"password": "a new password"}).status_code == 200
    assert db.rows("SELECT * FROM users") == [] and db.rows("SELECT * FROM sessions") == []


def test_password_change_ends_other_sessions(client):
    join(client)
    old = client.cookies[auth.COOKIE]
    assert client.post("/api/password", json={"current": "correct horse",
                                              "password": "another one"}).status_code == 200
    assert auth.user_for(old) is None
    assert client.get("/api/me").json()["user"]


@pytest.mark.parametrize("change", [{"email": "nope"}, {"name": "x"}, {"name": "<b>hi</b>"},
                                    {"password": "short"}])
def test_signup_validation(client, change):
    body = {"email": "a@b.co", "name": "Bob", "password": "long enough"} | change
    assert client.post("/api/signup", json=body).status_code == 400


def test_duplicates_secrets_and_cookie(client):
    join(client)
    for body in ({"email": "ANN@example.com", "name": "Zed"}, {"email": "z@z.zz", "name": "ANN"}):
        assert client.post("/api/signup", json={**body, "password": "long enough"}).status_code == 409
    stored = json.dumps(db.rows("SELECT * FROM users") + db.rows("SELECT * FROM sessions"))
    assert "correct horse" not in stored and client.cookies[auth.COOKIE] not in stored
    r = client.post("/api/login", json={"email": "ann@example.com", "password": "correct horse"})
    assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=lax" in r.headers["set-cookie"]


def test_login_is_throttled(client):
    codes = [client.post("/api/login", json={"email": "a@b.co", "password": "x"}).status_code
             for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_wrong_guesses_elsewhere_do_not_lock_the_owner_out(client):
    join(client)
    for _ in range(10):
        with pytest.raises(auth.UserError):
            auth.log_in("ann@example.com", "guess", "203.0.113.9")
    assert client.post("/api/login", json={"email": "ann@example.com",
                                           "password": "correct horse"}).status_code == 200


def test_security_headers_and_size_limit(client, monkeypatch):
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]
    assert "strict-transport-security" not in client.get("/").headers
    monkeypatch.setattr(config, "SECURE_COOKIES", True)
    assert "strict-transport-security" in client.get("/").headers
    assert client.post("/api/login", content=b"x" * 20_000).status_code == 413
    chunks = (b"x" * 5000 for _ in range(5))
    assert client.post("/api/login", content=chunks).status_code == 413


def test_injection_attempts_are_plain_text(client):
    join(client)
    evil = "x' OR '1'='1"
    assert client.post("/api/login", json={"email": evil, "password": evil}).status_code == 401
    assert client.get("/api/driver/x' OR '1'='1").status_code == 404
    assert client.put("/api/follow/x'; DROP TABLE users;--").status_code == 404
    assert client.get("/api/me").json()["user"]["name"] == "Ann"


def test_other_sites_cannot_post(client):
    assert client.post("/api/logout", headers={"Origin": "https://evil.example"}).status_code == 403


# --------------------------------------------------------- following and picks

def test_follow_and_favorite(client):
    assert client.put("/api/follow/d1").status_code == 401
    join(client)
    assert client.put("/api/follow/nobody").status_code == 404
    client.put("/api/follow/d1")
    client.put("/api/follow/d1")
    me = client.put("/api/favorite/d2").json()["user"]
    assert sorted(me["follows"]) == ["d1", "d2"] and me["favorite"] == "d2"
    followed = client.get("/api/home").json()["followed"]
    assert followed[0]["driver"]["id"] == "d2" and len(followed[0]["recent"]) == 5
    assert client.delete("/api/follow/d2").json()["user"]["favorite"] is None


def test_pick_scoring():
    from src import games as web
    podium = ["a", "b", "c"]
    assert web.pick_points(["a", "b", "c"], podium) == 30
    assert web.pick_points(["b", "a", "x"], podium) == 10
    assert web.pick_points(["x", "y", "z"], podium) == 0


def test_picks_from_entry_to_leaderboard(client):
    y, pick = client.year, {"p1": "d0", "p2": "d1", "p3": "d2"}
    assert client.put(f"/api/picks/{y}/5", json=pick).status_code == 401
    join(client)
    assert client.put(f"/api/picks/{y}/5", json={**pick, "p2": "d0"}).status_code == 400
    assert client.put(f"/api/picks/{y}/5", json={**pick, "p2": "zz"}).status_code == 400
    assert client.put(f"/api/picks/{y}/4", json=pick).status_code == 409   # already run
    assert client.put(f"/api/picks/{y}/6", json=pick).status_code == 409   # not open yet
    assert client.put(f"/api/picks/{y}/5", json=pick).status_code == 200
    assert client.get("/api/picks").json()["mine"][0]["points"] is None
    with db.connect() as con:
        con.executemany("INSERT INTO results (season, round, kind, driver_id, constructor_id, "
                        "grid, position, position_text, points) VALUES (?,5,'race',?,'t0',1,?,?,0)",
                        [(y, d, i, str(i)) for i, d in enumerate(["d0", "d2", "d5"], 1)])
    d = client.get("/api/picks").json()
    assert d["mine"][0]["points"] == 15
    assert d["leaderboard"] == [{"name": "Ann", "points": 15, "races": 1, "rank": 1}]


# -------------------------------------------------------------------- strategy

PLAN = {"start": "MEDIUM", "stops": [{"lap": 25, "tire": "HARD"}]}


@pytest.mark.parametrize("plan", [
    {"start": "MEDIUM", "stops": []},
    {"start": "MEDIUM", "stops": [{"lap": 20, "tire": "MEDIUM"}]},
    {"start": "WET", "stops": [{"lap": 20, "tire": "HARD"}]},
    {"start": "SOFT", "stops": [{"lap": 0, "tire": "HARD"}]},
    {"start": "SOFT", "stops": [{"lap": 53, "tire": "HARD"}]},
    {"start": "SOFT", "stops": [{"lap": 20, "tire": "HARD"}, {"lap": 20, "tire": "SOFT"}]},
    {"start": "SOFT", "stops": [{"lap": n, "tire": "HARD"} for n in range(5, 10)]}])
def test_illegal_plans_are_refused(client, plan):
    assert client.post("/api/strategy/race", json={"track": "monza", "plan": plan}).status_code == 400


def test_ai_plan_is_the_best_possible():
    calm = {"wear": 1.0, "safety_cars": []}
    best = strategy.run("spa", strategy.best_plan("spa"), calm)[-1]
    rng = random.Random(3)
    for _ in range(3000):
        laps = sorted(rng.sample(range(1, strategy.TRACKS["spa"]["laps"]), rng.randint(1, 3)))
        plan = {"start": rng.choice(strategy.TIRES),
                "stops": [{"lap": n, "tire": rng.choice(strategy.TIRES)} for n in laps]}
        if len({plan["start"], *(s["tire"] for s in plan["stops"])}) > 1:
            assert strategy.run("spa", plan, calm)[-1] >= best - 1e-6


def test_engine_basics():
    calm = {"wear": 1.0, "safety_cars": []}
    laps = strategy.run("monza", PLAN, calm)
    assert len(laps) == strategy.TRACKS["monza"]["laps"] and laps == sorted(laps)
    # Stopping under the safety car costs less than the same stop without one.
    early = {"start": "MEDIUM", "stops": [{"lap": 10, "tire": "HARD"}]}
    safety = {"wear": 1.0, "safety_cars": [(25, 4)]}
    gain = lambda c: strategy.run("monza", early, c)[-1] - strategy.run("monza", PLAN, c)[-1]
    assert gain(safety) > gain(calm)
    for track in strategy.TRACKS:
        assert strategy.draw_conditions(track, "x") == strategy.draw_conditions(track, "x")
        for r in strategy.rivals(track):
            assert strategy.validate(track, r["plan"]) == r["plan"]


@pytest.fixture
def playable(client, monkeypatch):
    with db.connect() as con:
        con.execute("UPDATE races SET circuit_id='monza'")
    day = ["2026-06-10"]
    monkeypatch.setattr(games, "today", lambda: day[0])
    client.day = day
    return client


def test_quick_race_includes_other_fans(playable):
    c, body = playable, {"track": "monza", "plan": PLAN}
    assert c.post("/api/strategy/race", json=body).json()["cars"]      # guests may play
    join(c, "Ann", "ann@example.com")
    c.post("/api/strategy/race", json=body)
    c.post("/api/logout")
    join(c, "Bob", "bob@example.com")
    cars = c.post("/api/strategy/race", json=body).json()["cars"]
    names = [x["name"] for x in cars]
    assert "Ann" in names and names.count("Bob") == 1 and any(x["ai"] for x in cars)
    assert cars[0]["gap"] == 0 and [x["gap"] for x in cars] == sorted(x["gap"] for x in cars)
    ann, bob = (next(x for x in cars if x["name"] == n) for n in ("Ann", "Bob"))
    assert ann["rank"] == bob["rank"]                                  # same plan, same place


def test_daily_race_is_secret_then_scored_once(playable):
    c = playable
    assert c.put("/api/strategy/daily", json=PLAN).status_code == 401
    join(c)
    assert c.put("/api/strategy/daily", json=PLAN).status_code == 200
    d = c.get("/api/strategy").json()["daily"]
    assert d["plan"] == PLAN and d["last"] is None and d["entries"] == 1
    assert c.get("/api/strategy/daily/2026-06-10").status_code == 404  # not before it closes
    c.day[0] = "2026-06-11"
    first = c.get("/api/leaderboards").json()["strategy"]
    assert c.get("/api/leaderboards").json()["strategy"] == first
    assert any(r["name"] == "Ann" and r["points"] > 0 for r in first) and any(r["ai"] for r in first)
    d = c.get("/api/strategy").json()["daily"]
    assert d["plan"] is None and d["last"]["mine"]["name"] == "Ann"
    assert "user_id" not in json.dumps(d)
    replay = c.get("/api/strategy/daily/2026-06-10").json()
    assert [x["rank"] for x in replay["cars"]] == [x["rank"] for x in d["last"]["top"]]
    assert c.post("/api/delete-account", json={"password": "correct horse"}).status_code == 200
    assert all(r["ai"] for r in c.get("/api/leaderboards").json()["strategy"])


# ---------------------------------------------------------------------- rewind

def test_rewind_hides_the_answer_until_played(playable):
    c = playable
    before = c.get("/api/rewind").json()
    assert before["played"] is None and not {"race", "season", "name", "podium"} & before.keys()
    pick = dict(zip(("p1", "p2", "p3"), [d["id"] for d in before["grid"][:3]]))
    assert c.put("/api/rewind", json=pick).status_code == 401
    join(c)
    assert c.put("/api/rewind", json={**pick, "p1": pick["p2"]}).status_code == 400
    assert c.put("/api/rewind", json={**pick, "p1": "zz"}).status_code == 400
    played = c.put("/api/rewind", json=pick).json()["played"]
    assert played["race"]["name"] and len(played["podium"]) == 3
    assert played["points"] == games.pick_points(list(pick.values()), [d["id"] for d in played["podium"]])
    assert c.put("/api/rewind", json=pick).status_code == 409          # one try a day
    board = c.get("/api/leaderboards").json()["rewind"]
    assert [r["name"] for r in board] == ["Ann"]                       # model score still hidden
    c.day[0] = "2026-06-11"
    assert {r["name"] for r in c.get("/api/leaderboards").json()["rewind"]} == {"Ann", "AI model"}


# ----------------------------------------------------------------------- media

def test_media_folder(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    assert client.get("/api/status").json()["media"]["drivers"] == {}
    (tmp_path / "media" / "drivers").mkdir(parents=True)
    for name in ("Driver1.JPG", "test-driver2.png", "d3.webp", "notes.txt"):
        (tmp_path / "media" / "drivers" / name).write_bytes(b"x")
    found = client.get("/api/status").json()["media"]["drivers"]
    assert set(found) == {"d1", "d2", "d3"}
    assert client.get(found["d1"]).headers["content-type"] == "image/jpeg"
    for path in ("/media/drivers/notes.txt", "/media/drivers/..%2F..%2Ftest.db", "/media/x/y.png"):
        assert client.get(path).status_code == 404
