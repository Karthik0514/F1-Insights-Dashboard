"""Replays, what-ifs, the spoiler shield, the time machine and the newer protections."""

import json

import pytest
from test_app import DRIVERS, client, join  # noqa: F401  (client is a fixture)

from src import app as web
from src import auth, config, db, media, openf1, replay, strategy

LAPS = 40


@pytest.fixture
def raced(client, monkeypatch):  # noqa: F811
    """Race 12 of 2024 with full lap data: d0 wins, one safety car, stops around lap 20."""
    track = next(iter(strategy.TRACKS))
    with db.connect() as con:
        con.execute("UPDATE races SET circuit_id=?", (track,))
        order = [r["driver_id"] for r in con.execute(
            "SELECT driver_id FROM results WHERE season=2024 AND round=12 ORDER BY position")]
        con.execute("INSERT INTO lap_sessions VALUES (1, 2024, 12, 'Race', 1)")
        for i, d in enumerate(order):
            laps = [90 + i * 0.1] * LAPS
            laps[19 + i % 2] += 20
            car = {"laps": laps, "pits": [{"lap": 20 + i % 2, "lane": 22 + i % 2, "still": 2.5}],
                   "stints": [{"tire": "MEDIUM", "from": 1, "to": 20 + i % 2, "age": 0},
                              {"tire": "HARD", "from": 21 + i % 2, "to": LAPS, "age": 0}]}
            con.execute("INSERT INTO race_laps VALUES (2024, 12, ?, ?)", (d, json.dumps(car)))
    openf1.store_events((2024, 12), [{"lap": 5, "kind": "SC", "on": True},
                                     {"lap": 7, "kind": "SC", "on": False}])
    client.order, client.track = order, track
    return client


def test_replay_follows_the_real_race(raced):
    d = raced.get("/api/replay/2024/12").json()
    assert d["laps"] == LAPS and d["slow"] == [["SC", 5, 7]]
    assert [c["driver"]["id"] for c in d["drivers"]] == raced.order
    assert d["drivers"][0]["places"][-1] == 1 and len(d["drivers"][0]["clock"]) == LAPS
    assert d["moments"][-1]["kind"] == "finish" and "wins" in d["moments"][-1]["text"]
    assert any(m["kind"] == "flag" and m["lap"] == 5 for m in d["moments"])
    assert raced.get("/api/replay/2024/1").status_code == 404


def test_what_if_keeps_the_real_plan_at_the_real_place(raced):
    info = raced.get("/api/whatif/2024/12").json()
    assert info["problem"] is None and len(info["drivers"]) == 10
    for d in info["drivers"]:
        r = raced.post("/api/whatif/2024/12", json={"driver": d["id"], "plan": d["plan"]}).json()
        assert r["place"] == r["actual"] == r["from"] == r["to"] and r["seconds"] == 0
        assert r["best"]["seconds"] <= 0


@pytest.mark.parametrize("plan", [
    {"start": "MEDIUM", "stops": []}, {"start": "MEDIUM", "stops": [{"lap": 40, "tire": "HARD"}]},
    {"start": "MEDIUM", "stops": [{"lap": 20, "tire": "MEDIUM"}]},
    {"start": "MEDIUM", "stops": [{"lap": 20, "tire": "WET"}]},
    {"start": "MEDIUM", "stops": [{"lap": n, "tire": "HARD"} for n in range(1, 30)]},
    {"start": "MEDIUM", "stops": [{"lap": -(10 ** 30), "tire": "HARD"}]}])
def test_what_if_refuses_impossible_plans(raced, plan):
    r = raced.post("/api/whatif/2024/12", json={"driver": "d1", "plan": plan})
    assert r.status_code == 400


def test_what_if_says_when_it_cannot_help(raced):
    openf1.store_events((2024, 12), [{"lap": 9, "kind": "RED", "on": True}])
    with db.connect() as con:
        con.execute("UPDATE lap_sessions SET loaded_at = 2")
    assert "red flag" in raced.get("/api/whatif/2024/12").json()["problem"]


def ask(c, path, driver, plan, **more):
    r = c.post(f"/api/{path}/2024/12", json={"driver": driver, "plan": plan, **more})
    assert r.status_code == 200, r.text
    return r.json()


def test_what_if_names_who_would_be_beaten(raced):
    plans = {d["id"]: d["plan"] for d in raced.get("/api/whatif/2024/12").json()["drivers"]}
    who = raced.order[4]
    same = ask(raced, "whatif", who, plans[who])
    assert len(same["rivals"]) == 9
    assert all(r["ahead"] == r["was_ahead"] and r["driver"]["last"] for r in same["rivals"])
    best = ask(raced, "whatif", who, same["best"]["plan"])
    assert all(b["ahead"] >= 0.5 for b, r in zip(best["rivals"], same["rivals"]) if r["was_ahead"])


def test_head_to_head_adds_up(raced):
    plans = {d["id"]: d["plan"] for d in raced.get("/api/whatif/2024/12").json()["drivers"]}
    a, b = raced.order[1], raced.order[0]
    d = ask(raced, "duel", a, plans[a], rival=b)
    assert d["gap"] > 0 and d["laps"]["plan"] is None and len(d["laps"]["real"]) == LAPS
    assert d["parts"]["pits"] == 1.0            # their stop really took a second longer
    assert sum(d["parts"].values()) == pytest.approx(d["gap"], abs=0.2)
    assert d["ahead"]["real"] == 0
    for lesson in d["lessons"]["driver"]:       # trying a lesson gives what it promised
        tried = ask(raced, "whatif", a, lesson["plan"])
        assert tried["seconds"] == pytest.approx(-lesson["seconds"], abs=0.11)
        after = ask(raced, "duel", a, lesson["plan"], rival=b)
        assert len(after["laps"]["plan"]) == LAPS and after["ahead"]["best"] is not None


def test_head_to_head_refuses_nonsense(raced):
    plan = {"start": "MEDIUM", "stops": [{"lap": 20, "tire": "HARD"}]}
    for driver, rival in (("d1", "d1"), ("d1", "nobody"), ("nobody", "d1")):
        r = raced.post("/api/duel/2024/12", json={"driver": driver, "rival": rival, "plan": plan})
        assert r.status_code == 400
    r = raced.post("/api/duel/2024/99", json={"driver": "d1", "rival": "d2", "plan": plan})
    assert r.status_code == 404


def test_contradictory_tire_records_are_left_out():
    stints = [{"tire": "SOFT", "from": 1, "to": 10}, {"tire": "HARD", "from": 11, "to": 40}]
    assert replay._playable({"stints": stints, "pits": [{"lap": 10}]}, 40)
    assert replay._playable({"stints": stints, "pits": []}, 40)
    assert not replay._playable({"stints": stints, "pits": [{"lap": 25}]}, 40)
    assert not replay._playable({"stints": stints, "pits": [{"lap": 10}, {"lap": 30}]}, 40)


def test_pictures_survive_a_small_spelling_mistake(client, monkeypatch, tmp_path):  # noqa: F811
    (tmp_path / "drivers").mkdir()
    for name in ("giovinnazi.jpg", "someone_else.jpg"):
        (tmp_path / "drivers" / name).write_bytes(b"x")
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path)
    with db.connect() as con:
        con.execute("INSERT INTO drivers (driver_id, given_name, family_name) "
                    "VALUES ('giovinazzi', 'Antonio', 'Giovinazzi')")
    assert media.manifest()["drivers"] == {"giovinazzi": "/media/drivers/giovinnazi.jpg"}


def test_pit_wall_compares_teams(raced):
    d = raced.get("/api/pitwall/2024").json()
    assert d["races"] == 1 and all(t["stops"] >= 5 for t in d["teams"])


def everything(c, headers):
    paths = ["home", "status", f"races/{c.year}", f"races/{c.year}/4", f"standings/{c.year}",
             f"drivers/{c.year}", f"predictions/{c.year}", f"pitwall/{c.year}", "picks",
             *(f"driver/{d}" for d in DRIVERS)]
    out = {}
    for p in paths:
        r = c.get(f"/api/{p}", headers=headers)
        assert r.status_code == 200, p
        out[p] = r.json()
    return out


def test_shield_hides_every_trace_of_an_unseen_race(client):  # noqa: F811
    """Changing the hidden result must not change a single byte that is sent."""
    shield = {"X-Seen": f"{client.year}-3"}
    before, open_ = everything(client, shield), everything(client, {})
    assert before[f"races/{client.year}/4"]["results"] == []
    assert open_[f"races/{client.year}/4"]["results"]
    assert before["status"]["hidden"]["round"] == 4 and open_["status"]["hidden"] is None
    assert before["home"]["races_done"] == 3
    with db.connect() as con:
        con.execute("UPDATE results SET position = 11 - position, points = 99 - points, "
                    "position_text = 'R' WHERE season=? AND round=4", (client.year,))
        con.execute("UPDATE standings SET points = 1000 - points WHERE season=?", (client.year,))
    assert everything(client, shield) == before
    assert everything(client, {}) != open_


def test_home_names_the_champion_of_the_last_full_season(client):  # noqa: F811
    d = client.get("/api/home").json()["champion"]
    assert d["season"] == client.year - 1 or d["season"] == 2024
    table = client.get(f"/api/standings/{d['season']}").json()["drivers"]
    assert d["entity_id"] == table[0]["entity_id"] and d["second"]["behind"] >= 0
    # On the morning of the final race that season has no champion yet.
    last = max(r["round"] for r in client.get(f"/api/races/{d['season']}").json()["races"])
    early = client.get("/api/home", headers={"X-As-Of": f"{d['season']}-{last}"}).json()
    assert early["champion"] is None or early["champion"]["season"] < d["season"]


def test_shield_is_off_once_everything_was_seen(client):  # noqa: F811
    d = client.get("/api/status", headers={"X-Seen": f"{client.year}-4"}).json()
    assert d["hidden"] is None and d["latest"][0]["round"] == 4


def test_time_machine_goes_back_to_race_morning(client):  # noqa: F811
    headers = {"X-As-Of": "2024-6"}
    home = client.get("/api/home", headers=headers).json()
    assert (home["season"], home["races_done"]) == (2024, 5)
    assert home["next"]["race"]["round"] == 6 and not home["next"]["race"]["started"]
    table = client.get("/api/standings/2024", headers=headers).json()["drivers"]
    assert [d["position"] for d in table] == list(range(1, 11))
    assert sum(d["wins"] for d in table) == 5
    # Nothing stays behind for the next visitor.
    assert client.get("/api/home").json()["season"] == client.year


def test_rebuilt_standings_match_the_official_table(client):  # noqa: F811
    query = "SELECT entity_id, points, wins FROM standings WHERE season=2024 ORDER BY entity_id"
    official = db.rows(query)
    token = db.moment.set((2024, 13, None))
    try:
        rebuilt = db.rows(query.replace("season=2024", "season=2024 AND kind='driver'"))
    finally:
        db.moment.reset(token)
    assert rebuilt == official


def test_traveling_past_the_shield_stays_hidden(client):  # noqa: F811
    headers = {"X-As-Of": f"{client.year}-4", "X-Seen": "2024-10"}
    assert client.get("/api/status", headers=headers).json()["hidden"]["round"] == 11


@pytest.mark.parametrize("value", ["2024-99", "x", "2024-6; DROP TABLE races", "9" * 40])
def test_bad_dates_never_fall_back_to_showing_everything(client, value):  # noqa: F811
    for name in ("X-As-Of", "X-Seen"):
        assert client.get("/api/home", headers={name: value}).status_code == 404


# ------------------------------------------------------------------ protections

def test_absurd_numbers_are_not_found(client):  # noqa: F811
    for path in (f"races/{10 ** 30}/1", f"races/2024/{10 ** 30}", f"driver/d1/strategy/{10 ** 30}",
                 f"replay/{10 ** 30}/1", f"whatif/2024/{10 ** 30}"):
        assert client.get(f"/api/{path}").status_code in (200, 404), path


@pytest.mark.parametrize("name", ["AI Strategist", "Fan Playbook", "AI model", "Admin", "adm1n",
                                  "аdmin", "Ａdmin", "Ädmin", "F1 Insights", "Official F1"])
def test_nobody_can_pose_as_the_site(client, name):  # noqa: F811
    r = client.post("/api/signup", json={"email": "x@example.com", "name": name,
                                         "password": "correct horse"})
    assert r.status_code == 400


@pytest.mark.parametrize("name", ["Aidan", "Badminton Bob", "José", "Дмитрий", "Oscar 81"])
def test_ordinary_names_are_fine(name):
    assert not auth._misleading(name)


def test_floods_are_slowed_down(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.LimitRate, "READS", 5)
    codes = [client.get("/api/me").status_code for _ in range(12)]
    assert 429 in codes and client.get("/").status_code == 200


def test_ipv6_visitors_are_counted_by_network():
    def visitor(host):
        return web.LimitRate.visitor({"client": (host, 1)})
    assert visitor("2001:db8::1") == visitor("2001:db8::ffff") != visitor("2001:db8:1::1")
    assert visitor("10.0.0.1") != visitor("10.0.0.2")


def test_old_races_are_loaded_again_for_replays(client):  # noqa: F811
    session = {"session_key": 7, "session_name": "Race", "date_start": "2024-03-01T12:00:00+00:00",
               "date_end": "2024-03-01T14:00:00+00:00"}
    with db.connect() as con:
        con.execute("INSERT INTO lap_sessions VALUES (7, 2024, 1, 'Race', 1)")
    assert openf1.due([session]) == [session]
    openf1.store_events((2024, 1), [])
    assert openf1.due([session]) == []


def test_race_control_messages_are_understood():
    def message(text, category="Other", lap=3):
        return {"date": "2024-03-01T12:00:00+00:00", "message": text, "category": category,
                "lap_number": lap}
    found = openf1.race_events([
        message("SAFETY CAR DEPLOYED", "SafetyCar"), message("VSC ENDING", "SafetyCar"),
        message("RED FLAG - RACE SUSPENDED"),
        message("FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR 4 (NOR) - TRACK LIMITS")], {4: "norris"})
    assert [(e["kind"], e["on"]) for e in found] == [
        ("SC", True), ("VSC", False), ("RED", True), ("PENALTY", True)]
    assert found[3]["driver"] == "norris"
    assert found[3]["text"] == "5-second time penalty for track limits"


def test_ratings_need_enough_races(raced):
    assert replay.ratings() == {}


@pytest.fixture
def rained(client, monkeypatch):  # noqa: F811
    """Race 12 of 2024 with rain from lap 10 to 25. The even cars took intermediates."""
    track = next(iter(strategy.TRACKS))
    with db.connect() as con:
        con.execute("UPDATE races SET circuit_id=?", (track,))
        order = [r["driver_id"] for r in con.execute(
            "SELECT driver_id FROM results WHERE season=2024 AND round=12 ORDER BY position")]
        con.execute("INSERT INTO lap_sessions VALUES (1, 2024, 12, 'Race', 1)")
        for i, d in enumerate(order):
            smart = i % 2 == 0
            laps = [90 + i * 0.1 + (12 if 10 <= n <= 25 and not smart else 3 if 10 <= n <= 25 else 0)
                    for n in range(1, LAPS + 1)]
            if smart:
                pits = [{"lap": 9, "lane": 22, "still": 2.5}, {"lap": 26, "lane": 22, "still": 2.5}]
                stints = [{"tire": "MEDIUM", "from": 1, "to": 9, "age": 0},
                          {"tire": "INTERMEDIATE", "from": 10, "to": 26, "age": 0},
                          {"tire": "HARD", "from": 27, "to": LAPS, "age": 0}]
            else:
                pits = [{"lap": 20, "lane": 22, "still": 2.5}]
                stints = [{"tire": "MEDIUM", "from": 1, "to": 20, "age": 0},
                          {"tire": "HARD", "from": 21, "to": LAPS, "age": 0}]
            for p in pits:
                laps[p["lap"] - 1] += 20
            con.execute("INSERT INTO race_laps VALUES (2024, 12, ?, ?)",
                        (d, json.dumps({"laps": laps, "pits": pits, "stints": stints})))
    openf1.store_events((2024, 12), [])
    client.order = order
    return client


def test_what_if_works_in_the_rain(rained):
    info = rained.get("/api/whatif/2024/12").json()
    assert info["problem"] is None and "INTERMEDIATE" in info["choices"]
    assert min(info["rain"][12:24]) > 5 and max(info["rain"][30:]) < 0
    slick = [d for d in info["drivers"] if d["plan"]["stops"][0]["tire"] == "HARD"][-1]
    real = ask(rained, "whatif", slick["id"], slick["plan"])
    assert real["place"] == real["actual"] and real["wet"]
    # The best call with hindsight goes to intermediates while it rains.
    assert "INTERMEDIATE" in {s["tire"] for s in real["best"]["plan"]["stops"]}
    better = ask(rained, "whatif", slick["id"], {"start": "MEDIUM", "stops": [
        {"lap": 9, "tire": "INTERMEDIATE"}, {"lap": 26, "tire": "HARD"}]})
    assert better["place"] < real["actual"] and better["seconds"] < 0


def test_rain_tires_lift_the_two_dry_tires_rule(rained):
    driver = rained.order[1]
    ask(rained, "whatif", driver, {"start": "MEDIUM", "stops": [
        {"lap": 9, "tire": "INTERMEDIATE"}, {"lap": 26, "tire": "MEDIUM"}]})
    r = rained.post("/api/whatif/2024/12", json={"driver": driver, "plan": {
        "start": "MEDIUM", "stops": [{"lap": 20, "tire": "MEDIUM"}]}})
    assert r.status_code == 400 and "two different dry tires" in r.text
