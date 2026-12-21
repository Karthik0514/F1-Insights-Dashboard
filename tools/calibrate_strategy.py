"""Rebuild src/strategy_tracks.json from real laps (about 15 minutes).

Usage: python -m tools.calibrate_strategy [cache folder]

Downloads tire stints, laps and pit stops for every race since 2023 from OpenF1
(CC BY-NC-SA 4.0), staying under its limit of 30 requests a minute. Then, for dry
laps without a safety car, it fits by least squares:

    lap time = driver's pace in that race + fuel effect * lap number
               + tire offset + tire wear * tire age

Each track's figures are blended with the average of all tracks, because one track
alone has too few laps to be reliable. Two rules are imposed where the data is too
noisy to show them: softer tires are faster when new, and they wear faster.
"""

import collections
import datetime as dt
import json
import pathlib
import sys
import time

import httpx
import numpy as np

from src import db

API = "https://api.openf1.org/v1/"
TIRES = ["SOFT", "MEDIUM", "HARD"]
OUT = pathlib.Path(__file__).resolve().parent.parent / "src" / "strategy_tracks.json"


def download(folder):
    client, last = httpx.Client(timeout=60), 0.0

    def get(path, **query):
        nonlocal last
        for _ in range(8):
            time.sleep(max(0, last + 2.1 - time.time()))
            last = time.time()
            try:
                r = client.get(API + path, params=query)
            except httpx.TransportError:
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return []
            time.sleep(10)
        raise SystemExit(f"OpenF1 is not responding for {path}")

    folder.mkdir(parents=True, exist_ok=True)
    sessions = []
    for year in range(2023, dt.date.today().year + 1):
        sessions += [s for s in get("sessions", session_name="Race", year=year)
                     if not s.get("is_cancelled")]
    (folder / "sessions.json").write_text(json.dumps(sessions))
    for s in sessions:
        file = folder / f"{s['session_key']}.json"
        if not file.exists():
            file.write_text(json.dumps({n: get(n, session_key=s["session_key"])
                                        for n in ("stints", "laps", "pit")}))


def collect(folder):
    """Clean laps, pit stop losses, safety cars and stint lengths per track."""
    calendar = {r["date"]: r for r in db.rows("SELECT * FROM races")}
    distance = {(r["season"], r["round"]): r["laps"] for r in db.rows(
        "SELECT season, round, MAX(laps) AS laps FROM results WHERE kind='race' GROUP BY 1, 2")}
    laps, stops, safety = [], [], collections.defaultdict(list)
    lengths, latest = collections.defaultdict(list), {}
    for s in json.loads((folder / "sessions.json").read_text()):
        day = dt.date.fromisoformat(s["date_start"][:10])
        race = next((calendar[d] for d in (str(day + dt.timedelta(n)) for n in (0, -1, 1))
                     if d in calendar), None)
        data = json.loads((folder / f"{s['session_key']}.json").read_text())
        if not race or not data["laps"] or not data["stints"]:
            continue
        track = race["circuit_id"]
        times = {(x["driver_number"], x["lap_number"]): x["lap_duration"]
                 for x in data["laps"] if x["lap_duration"]}
        tire = {}
        for x in data["stints"]:
            if x.get("lap_start") and x.get("lap_end"):
                for n in range(x["lap_start"], x["lap_end"] + 1):
                    age = (x["tyre_age_at_start"] or 0) + n - x["lap_start"]
                    tire[x["driver_number"], n] = (x["compound"], age, x["stint_number"])
        if sum(t[0] in ("INTERMEDIATE", "WET") for t in tire.values()) > 0.03 * len(tire):
            continue                                    # wet race
        into = {(p["driver_number"], p["lap_number"]) for p in data["pit"]}
        out = {(d, n + 1) for d, n in into}
        field = {}
        for n in range(1, max(k[1] for k in times) + 1):
            v = [t for k, t in times.items() if k[1] == n and k not in into and k not in out]
            if len(v) > 4:
                field[n] = float(np.median(v))
        if len(field) < 20:
            continue
        normal = float(np.median(list(field.values())))
        slow = {n for n, t in field.items() if t > 1.12 * normal and n > 1}
        spells = []
        for n in sorted(slow):
            if spells and n - spells[-1][-1] <= 1:
                spells[-1].append(n)
            else:
                spells.append([n])
        safety[track].append([len(x) for x in spells if len(x) >= 3])
        for d, n in into:
            if n > 1 and (d, n) in times and (d, n + 1) in times and {n, n + 1} <= field.keys():
                under = (n in slow) + (n + 1 in slow)
                if under != 1:
                    stops.append((track, under == 2,
                                  times[d, n] + times[d, n + 1] - field[n] - field[n + 1]))
        typical = collections.defaultdict(list)
        for (d, n), t in times.items():
            if n in field and n not in slow and n > 2:
                typical[d].append(t)
        typical = {d: np.median(v) for d, v in typical.items()}
        for (d, n), t in times.items():
            if (n < 3 or n not in field or slow & {n, n - 1, n - 2} or (d, n) in into
                    or (d, n) in out or (d, n) not in tire or d not in typical):
                continue
            name, age, _ = tire[d, n]
            if name in TIRES and t < 1.04 * typical[d]:
                laps.append((track, race["season"] * 100 + race["round"], d, n,
                             TIRES.index(name), age, t / normal * 90))
        longest = {}
        for (d, _), (name, age, stint) in tire.items():
            longest[d, stint] = (name, max(age + 1, longest.get((d, stint), (name, 0))[1]))
        for name, n in longest.values():
            lengths[track, name].append(n)
            lengths["all", name].append(n)
        laps_run = distance.get((race["season"], race["round"]))
        if laps_run:
            latest[track] = (normal, laps_run)
    return laps, stops, safety, lengths, latest


def fit(x):
    """Return fuel effect, soft and hard offsets against medium, and wear per tire."""
    kind, age, y = x[:, 3], x[:, 4], x[:, 5]
    features = np.column_stack([x[:, 2], kind == 0, kind == 2]
                               + [(kind == i) * age for i in range(3)]).astype(float)
    _, group = np.unique(x[:, 0] * 1000 + x[:, 1], return_inverse=True)
    keep, size = np.ones(len(y), bool), group.max() + 1
    for _ in range(4):                                  # drop outliers and refit
        count = np.bincount(group[keep], minlength=size).clip(1)

        def centre(v):
            return v - (np.bincount(group[keep], v[keep], size) / count)[group]
        a, b = np.column_stack([centre(f) for f in features.T]), centre(y)
        w = np.linalg.lstsq(a[keep], b[keep], rcond=None)[0]
        left = b - a @ w
        keep = np.abs(left) < 3 * 1.48 * np.median(np.abs(left[keep]))
    return w


def main():
    folder = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data/openf1")
    if not (folder / "sessions.json").exists():
        download(folder)
    laps, stops, safety, lengths, latest = collect(folder)
    where = np.array([x[0] for x in laps])
    table = np.array([x[1:] for x in laps], dtype=float)
    overall = fit(table)
    green = np.median([t for _, sc, t in stops if not sc])
    cheap = float(np.median([t for _, sc, t in stops if sc]) / green)
    spells = sum(len(x) for races in safety.values() for x in races)
    rate = spells / sum(len(r) for r in safety.values())
    print(f"{len(laps)} laps, {spells} safety cars, average fit {overall.round(4)}, "
          f"stop under safety car costs {cheap:.2f} of normal")
    tracks = {}
    for track, (lap, distance) in sorted(latest.items()):
        own = fit(table[where == track])
        w = np.concatenate([0.5 * own[:1] + 0.5 * overall[:1],
                            0.3 * own[1:3] + 0.7 * overall[1:3],
                            0.6 * own[3:] + 0.4 * overall[3:]])
        soft, hard = min(w[1], -0.15), max(w[2], 0.10)
        wear = sorted((max(v, 0.01) for v in w[3:]), reverse=True)
        life = []
        for name in TIRES:
            here, everywhere = lengths[track, name], lengths["all", name]
            usual = np.percentile(everywhere, 90) / 58 * distance
            own_life = np.percentile(here, 90) if len(here) > 4 else usual
            life.append(round(0.6 * own_life + 0.4 * usual))
        life = sorted(life)
        scale = lap / 90
        races = safety[track]
        tracks[track] = {
            "laps": distance, "lap": round(lap, 2), "fuel": round(-w[0] * scale, 4),
            "pit": round(float(np.median([t for c, sc, t in stops if c == track and not sc])), 1),
            "safety_car": round((sum(len(x) for x in races) + 3 * rate) / (len(races) + 3), 2),
            "tires": {name: {"offset": round(o * scale, 3), "wear": round(v * scale, 4), "life": n}
                      for name, o, v, n in zip(TIRES, (soft, 0.0, hard), wear, life)}}
    OUT.write_text(json.dumps({"races": sum(len(r) for r in safety.values()), "laps": len(laps),
                               "safety_car_stop": round(cheap, 2), "tracks": tracks}, indent=1))


if __name__ == "__main__":
    main()
