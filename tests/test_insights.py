"""Lap data, telemetry, reasons for misses, learning from fans, and the admin page."""

import json
import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from test_app import DRIVERS, client, join  # noqa: F401  (client is a fixture)

from src import admin, app as web
from src import auth, db, games, insights, openf1, strategy

START = datetime(2024, 3, 2, 12, tzinfo=timezone.utc)
PASSWORD = "four random words here"


def stamp(seconds):
    return (START + timedelta(seconds=seconds)).isoformat()


# -------------------------------------------------------------------- lap data

def practice_laps(pace):
    """Eight cars do one fast lap and then a ten-lap run on hard tires."""
    laps, stints = [], []
    for car, gap in pace.items():
        for n, t in enumerate([80 + gap] + [84 + gap] * 10, 1):
            laps.append({"driver_number": car, "lap_number": n, "lap_duration": t})
        stints.append({"driver_number": car, "compound": "HARD", "lap_start": 2, "lap_end": 11})
    return laps, stints


def test_long_runs_are_measured_against_the_field():
    laps, stints = practice_laps({n: n * 0.1 for n in range(8)})
    # A tire stint for a car without any timed laps must not matter.
    stints.append({"driver_number": 99, "compound": "HARD", "lap_start": 1, "lap_end": 9})
    rows = openf1.practice_rows(laps, stints)
    assert set(rows) == set(range(8))
    assert rows[0][0] == 0 and rows[0][1] < 0 < rows[7][1]
    assert rows[7][1] - rows[0][1] == pytest.approx(100 * 0.7 / 80, abs=0.01)
    assert openf1.practice_rows([], []) == {}


def test_telemetry_is_resampled_by_distance():
    lap = {"date_start": stamp(0), "lap_duration": 80.0, "duration_sector_1": 20.0,
           "duration_sector_2": 30.0, "duration_sector_3": 30.0}
    car = [{"date": stamp(i / 4), "speed": 100 if i < 160 else 300, "throttle": 100, "brake": 0}
           for i in range(1, 320)]
    found = openf1.trace(lap, car)
    assert len(found["speed"]) == openf1.SAMPLES and found["top"] == 300
    assert found["time"][0] == 0 and found["time"][-1] == 80
    assert found["time"] == sorted(found["time"])
    # Half the time at 100 km/h covers a quarter of the distance.
    assert found["time"][openf1.SAMPLES // 4] == pytest.approx(40, abs=1)
    assert openf1.trace(lap, car[:100] + car[150:]) is None         # a gap in the data


def test_sessions_are_matched_and_loaded_once(client):
    session = {"session_key": 1, "session_name": "Practice 1", "is_cancelled": False,
               "date_start": "2024-02-28T12:00:00+00:00", "date_end": "2024-02-28T13:00:00+00:00"}
    assert openf1.race_for(session) == (2024, 1)
    assert openf1.due([session, {**session, "session_key": 2, "session_name": "Day 1"}]) == [session]

    class Fake:
        def get(self, path, _query):
            laps, stints = practice_laps({n: n * 0.1 for n in range(8)})
            return laps if path == "laps" else stints
    assert openf1.load_session(Fake(), session, (2024, 1), False)
    assert db.row("SELECT COUNT(*) AS n FROM practice")["n"] > 0
    assert openf1.due([session]) == []


def add_laps(year, round_, slow=(), extra_stop=()):
    """Store a 50-lap race in which some drivers are slow or stop twice."""
    rows = {}
    for i, d in enumerate(DRIVERS):
        stops = [20, 35] if d in extra_stop else [20]
        rows[d] = {"laps": [90 + i * 0.01 + (1.5 if d in slow else 0)] * 50,
                   "stints": [{"tire": "SOFT", "from": 1, "to": 20, "age": 0},
                              {"tire": "HARD", "from": 21, "to": 50, "age": 0}],
                   "pits": [{"lap": n, "lane": 24.0, "still": 2.5} for n in stops]}
    with db.connect() as con:
        for d, r in rows.items():
            con.execute("INSERT OR REPLACE INTO race_laps VALUES (?,?,?,?)",
                        (year, round_, d, json.dumps(r)))
        con.execute("INSERT OR REPLACE INTO lap_sessions VALUES (?,?,?,'Race',?)",
                    (year * 100 + round_, year, round_, time.time_ns()))


def test_driver_strategy_and_race_strategies(client):
    add_laps(2024, 1, extra_stop=["d3"])
    r = client.get("/api/driver/d3/strategy/2024").json()
    assert r["races"][0]["stops"] == 2 and r["races"][0]["field_stops"] == 1
    assert r["starts"] == {"SOFT": 1} and r["tires"] == {"SOFT": 20, "HARD": 30}
    assert r["still"] == 2.5 and r["first_stop"] == 0.4
    rows = client.get("/api/races/2024/1").json()["strategies"]["rows"]
    assert len(rows) == 10 and rows[0]["stints"][0]["tire"] == "SOFT"
    assert client.get("/api/driver/nobody/strategy/2024").status_code == 404
    assert client.get("/api/races/2024/2").json()["strategies"]["rows"] == []


def test_telemetry_compares_two_drivers(client):
    lap = {"lap": 80.0, "sectors": [20, 30, 30], "top": 330, "full_throttle": 0.6, "braking": 0.2,
           "speed": [100] * 160, "throttle": [100] * 160, "brake": [0] * 160, "time": [0] * 160}
    with db.connect() as con:
        for i, d in enumerate(("d0", "d1", "d5")):
            con.execute("INSERT INTO telemetry VALUES (?,?,?,?)",
                        (client.year, 2, d, json.dumps({**lap, "lap": 80 + i / 10})))
    r = client.get("/api/driver/d0/telemetry").json()
    assert r["against"]["id"] == "d1"                       # the teammate, by default
    assert r["fastest"]["id"] == "d0" and r["trend"][0]["gap"] == 0
    assert client.get("/api/driver/d0/telemetry?vs=d5").json()["against"]["id"] == "d5"
    assert client.get("/api/driver/d0/telemetry?vs=junk&round=99").status_code == 200
    assert client.get("/api/driver/d7/telemetry").json() == {"lap": None}


def test_misses_come_with_evidence(client):
    entries = [{"driver_id": d, "position": i, "position_text": str(i), "status": "Finished"}
               for i, d in enumerate(["d5", "d1", "d2", "d3", "d4", "d6", "d7", "d8", "d9", "d0"], 1)]
    entries[-1].update(position_text="R", status="Engine")
    found = {m["driver"]: m for m in insights.review(2024, 9, DRIVERS, entries)}
    assert found["d0"]["reasons"] == [{"kind": "luck", "text": "Did not finish (engine)"}]
    assert found["d5"]["reasons"][0]["text"] == "1 driver predicted ahead did not finish"

    for rnd in (1, 2, 3):
        add_laps(2024, rnd)
    add_laps(2024, 4, slow=["d0"], extra_stop=["d0"])
    entries[-1].update(position_text="10", status="Finished")
    found = {m["driver"]: m for m in insights.review(2024, 4, DRIVERS, entries)}
    assert {r["kind"] for r in found["d0"]["reasons"]} == {"strategy", "pace"}


# ---------------------------------------------------------- learning from fans

def test_ai_learns_only_proven_plans(client):
    join(client)
    good = strategy.best_plan("monza")
    bad = {"start": "SOFT", "stops": [{"lap": 1, "tire": "HARD"}]}
    for track, plan in (("monza", bad), ("spa", strategy.best_plan("spa"))):
        assert client.post("/api/strategy/race", json={"track": track, "plan": plan}).status_code == 200
    games.learn_plans()
    monza = db.row("SELECT * FROM learned_plans WHERE track='monza'")
    assert not monza["proven"] and monza["gain"] < 0
    names = {r["name"]: r["plan"] for r in games.rivals("monza")}
    assert names["AI Strategist"] == good and names["Fan Playbook"] == bad
    # A plan that equals the AI's own is no news.
    assert not db.row("SELECT proven FROM learned_plans WHERE track='spa'")["proven"]
    assert "Fan Playbook" not in {r["name"] for r in games.rivals("spa")}
    learned_at = monza["learned_at"]
    games.learn_plans()                                     # nothing new, so nothing to do
    assert db.row("SELECT learned_at FROM learned_plans WHERE track='monza'")["learned_at"] == learned_at


def test_todays_entries_stay_secret_from_the_playbook(client):
    join(client)
    with db.connect() as con:
        con.execute("INSERT INTO daily_entries VALUES (1, ?, 'monza', ?)",
                    (games.today(), json.dumps(strategy.best_plan("monza"))))
    games.learn_plans()
    assert not db.row("SELECT 1 FROM learned_plans")


# ----------------------------------------------------------------------- admin

@pytest.fixture
def private(client, monkeypatch):
    monkeypatch.setattr(admin, "attempts", auth.Throttle(5, 900))
    monkeypatch.setattr(admin, "all_attempts", auth.Throttle(40, 900))
    return client, admin.create()


def test_admin_address_is_invisible(private):
    c, secret = private
    wrong = "x" * len(secret)
    assert "admin.js" in c.get(f"/{secret}").text
    assert c.get(f"/{secret}").headers["x-robots-tag"] == "noindex"
    assert c.get(f"/{wrong}").text == c.get("/anything").text       # like any unknown page
    for path in ("state", "dashboard"):
        r = c.get(f"/api/admin/{wrong}/{path}")
        assert (r.status_code, r.json()) == (404, c.get("/api/nothing").json())
    assert c.post(f"/api/admin/{wrong}/setup", json={"password": PASSWORD}).status_code == 404
    assert c.get("/admin").text == c.get("/anything").text
    assert secret not in json.dumps(db.rows("SELECT * FROM meta"))  # only a hash is stored


def test_admin_password_and_session(private):
    c, secret = private
    base = f"/api/admin/{secret}"
    assert c.get(f"{base}/state").json() == {"setup": True, "signed_in": False}
    assert c.get(f"{base}/dashboard").status_code == 401
    assert c.post(f"{base}/setup", json={"password": "short"}).status_code == 400
    r = c.post(f"{base}/setup", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and f"path={base}".lower() in cookie
    assert c.get(f"{base}/dashboard").status_code == 200
    # The first password cannot be replaced through the setup form.
    assert c.post(f"{base}/setup", json={"password": "another long password"}).status_code == 409
    old = c.cookies.get("f1_admin", path=base)
    assert c.post(f"{base}/password", json={"current": PASSWORD, "password": "a brand new password"}
                  ).status_code == 200
    assert not admin.signed_in(old)
    assert c.post(f"{base}/logout").status_code == 200
    assert c.get(f"{base}/dashboard").status_code == 401
    assert c.post(f"{base}/login", json={"password": PASSWORD}).status_code == 401
    assert c.post(f"{base}/login", json={"password": "a brand new password"}).status_code == 200
    assert "a brand new password" not in json.dumps(db.rows("SELECT * FROM meta"))
    # A new address switches the old one off, including its password and sessions.
    new = admin.create()
    assert c.get(f"{base}/dashboard").status_code == 404
    assert c.get(f"/api/admin/{new}/state").json()["setup"]


def test_admin_login_is_throttled_and_setup_expires(private):
    c, secret = private
    base = f"/api/admin/{secret}"
    with db.connect() as con:
        db.set_meta(con, "admin_setup_until", int(time.time()) - 1)
    assert c.post(f"{base}/setup", json={"password": PASSWORD}).status_code == 403
    with db.connect() as con:
        db.set_meta(con, "admin_password", auth._hash(PASSWORD))
    codes = [c.post(f"{base}/login", json={"password": "wrong"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert c.post(f"{base}/login", json={"password": PASSWORD}).status_code == 429


def test_fans_are_not_admins(private):
    c, secret = private
    join(c)
    assert c.get(f"/api/admin/{secret}/dashboard").status_code == 401


def test_dashboard_numbers(private):
    c, secret = private
    join(c)
    c.put("/api/favorite/d1")
    c.get("/api/status?page=home")
    c.get("/api/status?page=home")
    c.get("/api/status?page=<script>")                      # unknown pages are not stored
    c.get("/api/status")
    c.post(f"/api/admin/{secret}/setup", json={"password": PASSWORD})
    d = c.get(f"/api/admin/{secret}/dashboard").json()
    assert d["fans"] == {"total": 1, "new_week": 1, "active_today": 1, "active_week": 1,
                         "active_month": 1, "with_favorite": 1}
    assert d["pages"] == [{"page": "home", "views": 2}] and d["views"][-1] == 2
    assert d["favorites"][0]["id"] == "d1" and d["favorites"][0]["favorites"] == 1
    assert d["list"][0]["name"] == "Ann" and "ann@example.com" not in json.dumps(d)
    assert d["model"]["races"] == 16 and len(d["days"]) == 30


def test_private_address_stays_out_of_the_log():
    secret = "A" * 43
    for path in (f"/{secret}", f"/api/admin/{secret}/state"):
        record = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d',
                                   ("1.2.3.4", "GET", path, "1.1", 200), None)
        web.HideAddress().filter(record)
        assert secret not in record.getMessage() and "[hidden]" in record.getMessage()
