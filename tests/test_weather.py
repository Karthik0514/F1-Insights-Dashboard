"""Rain in the model, the race-day forecast, the race weekend panel and the AI page."""

import json
import random
import sqlite3

import pytest
from test_app import DRIVERS, client  # noqa: F401  (client is a fixture)

from src import config, db, predictions, strategy, weather
from src.ml.race_predictor import RacePredictor

SKY = {"rain": 80, "mm": 2.0, "air": 14, "wind": 20, "summary": "Rain is likely", "wet": 0.8}


def _races(n=60, wet_every=5, seed=3):
    """Dry races follow the grid closely. Wet ones are a lottery."""
    rng, out = random.Random(seed), []
    for i in range(n):
        wet = 1.0 if i % wet_every == 0 else 0.0
        grid = sorted(DRIVERS, key=lambda d: int(d[1]) + rng.gauss(0, 1))
        noise = 30 if wet else 0.7
        order = sorted(DRIVERS, key=lambda d: grid.index(d) + rng.gauss(0, noise))
        out.append({"year": 2020 + i // 20, "round": i % 20 + 1, "entries": [
            {"driver": d, "constructor": f"t{int(d[1]) // 2}", "grid": grid.index(d) + 1,
             "position": order.index(d) + 1, "finished": True, "wet": wet} for d in DRIVERS]})
    return out


def test_rain_makes_the_model_less_sure():
    model = RacePredictor().train(_races())
    assert model.calm > 0.3 and len(model.wet_races) >= 8
    entries = [{"driver": d, "constructor": f"t{int(d[1]) // 2}", "grid": i + 1}
               for i, d in enumerate(DRIVERS)]
    dry = model.predict(entries)
    wet = model.predict([{**e, "wet": 1.0} for e in entries])
    assert wet[0]["win"] < dry[0]["win"]
    assert sum(p["win"] for p in wet) == pytest.approx(1)
    # Leaving out "wet" is the same as a dry race.
    assert model.predict([{**e, "wet": 0.0} for e in entries]) == dry


def test_past_predictions_do_not_know_the_weather():
    races = _races()
    blind = [p for _, p in RacePredictor().walk(races, 30)]
    told = [p for _, p in RacePredictor().walk(races, 30, weather_known=True)]
    wet_races = [i for i, r in enumerate(races[30:]) if r["entries"][0]["wet"]]
    assert blind[wet_races[0]] != told[wet_races[0]]
    dry = next(i for i, r in enumerate(races[30:]) if not r["entries"][0]["wet"])
    assert blind[dry] == told[dry]


@pytest.mark.parametrize("rain, mm, summary", [(5, 0, "Dry"), (40, 0.1, "Showers are possible"),
                                                (90, 3, "Rain is likely")])
def test_outlook(rain, mm, summary):
    text, wet = weather.outlook(rain, mm)
    assert text == summary and 0 <= wet <= 1


def test_wetness_from_tires(client):
    stints = [{"tire": "INTERMEDIATE", "from": 1, "to": 20}, {"tire": "MEDIUM", "from": 21, "to": 50}]
    with db.connect() as con:
        con.execute("INSERT INTO race_laps VALUES (2024, 3, 'd0', ?)",
                    (json.dumps({"stints": stints, "laps": [], "pits": []}),))
    assert weather.wetness()[(2024, 3)] == pytest.approx(0.4)


class FakeHTTP:
    def __init__(self, hours):
        self.hours, self.calls = hours, 0

    def get(self, url, params):
        self.calls += 1
        assert set(params) >= {"latitude", "longitude", "hourly"}
        hours = self.hours

        class Answer:
            def raise_for_status(self):
                pass

            def json(self):
                return {"hourly": hours}
        return Answer()


def _next_race(client):
    race = predictions.next_race()
    with db.connect() as con:
        con.execute("UPDATE races SET lat=1.5, lng=2.5 WHERE season=? AND round=?",
                    (race["season"], race["round"]))
    return predictions.next_race()


def test_forecast_reads_the_race_hours_and_is_kept(client):
    race = _next_race(client)
    start = weather.sync.race_start(race)
    stamps = [start.replace(hour=h).strftime("%Y-%m-%dT%H:00") for h in range(24)]
    at = stamps.index(start.strftime("%Y-%m-%dT%H:00"))
    rain = [0] * 24
    rain[at + 1] = 70
    fake = FakeHTTP({"time": stamps, "precipitation_probability": rain, "precipitation": [1.0] * 24,
                     "temperature_2m": [20] * 24, "wind_speed_10m": [10] * 24})
    sky = weather.forecast(race, fake)
    assert sky["rain"] == 70 and sky["summary"] == "Rain is likely" and sky["wet"] == 0.7
    assert weather.forecast(race, fake) == sky and fake.calls == 1


def test_no_forecast_without_a_place_or_in_the_time_machine(client):
    race = predictions.next_race()
    assert weather.forecast(race, FakeHTTP({})) is None
    race = _next_race(client)
    token = db.moment.set((race["season"], race["round"], None))
    try:
        assert weather.forecast(race, FakeHTTP({})) is None
    finally:
        db.moment.reset(token)


def test_rain_forecast_reaches_the_prediction_and_home(client, monkeypatch):
    monkeypatch.setattr(weather, "forecast", lambda race, client=None: SKY)
    predictions._latest.clear()
    predictions.refresh()
    race = predictions.next_race()
    assert predictions.get(race["season"], race["round"])["weather"] == SKY
    d = client.get("/api/home").json()["next"]
    assert d["weather"]["summary"] == "Rain is likely" and d["prediction"]["weather"] == SKY
    assert d["strategy"] is None            # the made-up circuit has no tire figures


def test_strategy_recommendation_is_legal_and_explains_itself():
    plan = strategy.recommend("bahrain")
    assert strategy.validate("bahrain", plan["plan"]) == plan["plan"]
    assert 0 < plan["fastest"] <= 1 and all(o["behind"] >= 0 for o in plan["others"])
    assert strategy.recommend("nowhere") is None


def test_weekend_strategy_mentions_the_rain_rule(client, monkeypatch):
    monkeypatch.setattr(weather, "forecast", lambda race, client=None: SKY)
    with db.connect() as con:
        con.execute("UPDATE races SET circuit_id='bahrain'")
    d = client.get("/api/home").json()["next"]
    assert d["strategy"]["stops"] >= 1 and d["strategy"]["rain"] == strategy.RAIN_RULE


def test_ai_page(client):
    d = client.get("/api/ai").json()
    assert d["predicted"] > 0 and d["called"] <= d["predicted"]
    assert d["podiums"] <= 3 * d["predicted"] and d["strategy"]["tracks"] == len(strategy.TRACKS)
    assert d["rain"]["races"] == 0 and d["next"]["race"]["round"] == 5


def test_old_databases_get_coordinates(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as con:
        con.execute("""CREATE TABLE races (season INTEGER, round INTEGER, name TEXT NOT NULL,
            circuit_id TEXT NOT NULL, circuit_name TEXT NOT NULL, locality TEXT, country TEXT,
            date TEXT NOT NULL, time TEXT, sessions TEXT NOT NULL DEFAULT '{}',
            PRIMARY KEY (season, round))""")
    monkeypatch.setattr(config, "DB_PATH", path)
    db.init()
    with sqlite3.connect(path) as con:
        columns = [r[1] for r in con.execute("PRAGMA table_info(races)")]
    assert columns[-2:] == ["lat", "lng"]
