"""Tire strategy races on figures fitted to real laps (see tools/calibrate_strategy.py).

Every car is equally fast, so only the strategy decides. A lap takes the track's
normal lap time, plus the tire's offset, plus wear for each lap of tire age. Past the
longest stint teams normally attempt, wear grows quickly. Each stop costs the track's
real pit loss, and less while the safety car is out. Cars do not hold each other up.
"""

import json
import random
from functools import lru_cache
from pathlib import Path

DATA = json.loads((Path(__file__).parent / "strategy_tracks.json").read_text())
TRACKS = DATA["tracks"]
TIRES = ("SOFT", "MEDIUM", "HARD")
MAX_STOPS = 4
CLIFF = 0.04            # seconds per lap, per squared lap past the normal tire life
SAFETY_CAR_PACE = 1.35  # lap time behind the safety car, relative to normal
SAFETY_CAR_LAPS = (3, 6)

# Computer rivals: name, allowed stops, required starting tire.
RIVALS = (("AI Strategist", (1, 2, 3, 4), None), ("AI One-Stopper", (1,), None),
          ("AI Two-Stopper", (2,), None), ("AI Three-Stopper", (3,), None),
          ("AI Long Game", (1, 2), "HARD"))


def validate(track_id, plan):
    """Return a clean plan, or raise ValueError with a message for the player."""
    if track_id not in TRACKS:
        raise ValueError("That track is not available.")
    laps = TRACKS[track_id]["laps"]
    start, stops = plan["start"], [(int(s["lap"]), s["tire"]) for s in plan["stops"]]
    if start not in TIRES or any(t not in TIRES for _, t in stops):
        raise ValueError("Choose soft, medium or hard tires.")
    if not 1 <= len(stops) <= MAX_STOPS:
        raise ValueError(f"Plan between 1 and {MAX_STOPS} pit stops.")
    numbers = [n for n, _ in stops]
    if numbers != sorted(set(numbers)) or numbers[0] < 1 or numbers[-1] >= laps:
        raise ValueError(f"Pit stops must be on different laps from 1 to {laps - 1}.")
    if len({start, *(t for _, t in stops)}) < 2:
        raise ValueError("The rules require at least two different tires in a dry race.")
    return {"start": start, "stops": [{"lap": n, "tire": t} for n, t in stops]}


def tire_loss(track, tire, age, wear=1.0):
    """Seconds lost on one lap, against a new medium tire."""
    t = track["tires"][tire]
    over = max(0, age + 1 - t["life"])
    return t["offset"] + wear * (t["wear"] * age + CLIFF * over * over)


def draw_conditions(track_id, seed):
    """Random race conditions: how hard the track is on tires, and safety cars."""
    track, rng = TRACKS[track_id], random.Random(seed)
    cars = []
    chance = min(0.9, track["safety_car"])
    while rng.random() < chance and len(cars) < 2:
        length = rng.randint(*SAFETY_CAR_LAPS)
        first = rng.randint(3, track["laps"] - length - 3)
        if all(abs(first - f) > 10 for f, _ in cars):
            cars.append((first, length))
        chance *= 0.4
    return {"wear": round(rng.uniform(0.85, 1.2), 2), "safety_cars": sorted(cars)}


def run(track_id, plan, conditions):
    """Race time at the end of every lap."""
    track = TRACKS[track_id]
    slow = {n for first, length in conditions["safety_cars"]
            for n in range(first, first + length)}
    stops = {s["lap"]: s["tire"] for s in plan["stops"]}
    tire, age, clock, laps = plan["start"], 0.0, 0.0, []
    for lap in range(1, track["laps"] + 1):
        base = track["lap"] + track["fuel"] * (track["laps"] / 2 - lap)
        if lap in slow:
            clock += base * SAFETY_CAR_PACE
            age += 0.4                                  # slow laps are easy on tires
        else:
            clock += base + tire_loss(track, tire, age, conditions["wear"])
            age += 1
        if lap in stops:
            clock += track["pit"] * (DATA["safety_car_stop"] if lap in slow else 1)
            tire, age = stops[lap], 0.0
        laps.append(clock)
    return laps


@lru_cache(maxsize=256)
def best_plan(track_id, allowed=(1, 2, 3, 4), start=None):
    """The fastest legal plan for a normal race, found by dynamic programming.

    It covers every combination of tires and pit laps, but it cannot know about a
    safety car or unusual tire wear in advance.
    """
    track, laps = TRACKS[track_id], TRACKS[track_id]["laps"]
    cost = {}
    for tire in TIRES:
        total = [0.0]
        for age in range(laps):
            total.append(total[-1] + tire_loss(track, tire, age))
        cost[tire] = total
    # State after a stop count: (last lap, tires used) -> (time, plan so far)
    states = {(n, frozenset([t])): (cost[t][n], ((n, t),))
              for t in TIRES if start in (None, t) for n in range(1, laps)}
    best = None
    for count in range(1, max(allowed) + 1):
        following = {}
        for (done, used), (time, stints) in states.items():
            for tire in TIRES:
                now = used | {tire}
                if count in allowed and len(now) > 1:
                    total = time + track["pit"] + cost[tire][laps - done]
                    if best is None or total < best[0]:
                        best = (total, stints + ((laps, tire),))
                if count < max(allowed):
                    for lap in range(done + 1, laps):
                        value = time + track["pit"] + cost[tire][lap - done]
                        key = (lap, now)
                        if key not in following or value < following[key][0]:
                            following[key] = (value, stints + ((lap, tire),))
        states = following
    stints = best[1]
    return {"start": stints[0][1],
            "stops": [{"lap": stints[i][0], "tire": stints[i + 1][1]}
                      for i in range(len(stints) - 1)]}


def rivals(track_id, learned=None):
    """Computer entries. A rival whose plan matches an earlier one sits out.

    learned: a plan first used by a fan that has proven better than the calculated one.
    """
    out = []
    for i, (name, stops, start) in enumerate(RIVALS):
        plan = learned if learned and i == 0 else best_plan(track_id, stops, start)
        if all(plan != e["plan"] for e in out):
            out.append({"name": name, "plan": plan, "ai": True})
    return out


def times_under(track_id, plan, seeds):
    """Race time of a plan under each of the given random conditions."""
    return [run(track_id, plan, draw_conditions(track_id, seed))[-1] for seed in seeds]


def race(track_id, entries, conditions):
    """Run all entries. Returns them in finishing order with rank, gap and laps."""
    out = [{**e, "laps": run(track_id, e["plan"], conditions)} for e in entries]
    out.sort(key=lambda e: e["laps"][-1])
    for i, e in enumerate(out):
        e["gap"] = round(e["laps"][-1] - out[0]["laps"][-1], 2)
        tied = i and round(e["laps"][-1], 6) == round(out[i - 1]["laps"][-1], 6)
        e["rank"] = out[i - 1]["rank"] if tied else i + 1
    return out


# FIA tire rules the race weekend advice follows.
RAIN_RULE = ("If it rains, intermediates suit a damp track and full wets heavy rain. "
             "Once a car has used rain tires, the rule that every car must use two "
             "different dry tires no longer applies.")


@lru_cache(maxsize=64)
def recommend(track_id, races=300):
    """The plan we would race: the best one-, two- and three-stop plans, each run through
    the same random races (safety cars, tire wear), and the fastest on average kept.

    Returns None for a track without fitted figures.
    """
    if track_id not in TRACKS:
        return None
    options = []
    for stops in (1, 2, 3):
        plan = best_plan(track_id, (stops,))
        if all(plan != o["plan"] for o in options):
            options.append({"stops": stops, "plan": plan})
    seeds = range(races)
    times = [times_under(track_id, o["plan"], seeds) for o in options]
    fastest = [min(range(len(options)), key=lambda i: times[i][s]) for s in seeds]
    for i, o in enumerate(options):
        o["mean"] = sum(times[i]) / races
        o["fastest"] = fastest.count(i) / races
    options.sort(key=lambda o: o["mean"])
    best = options[0]
    return {"plan": best["plan"], "stops": best["stops"], "fastest": best["fastest"],
            "races": races, "laps": TRACKS[track_id]["laps"], "pit": TRACKS[track_id]["pit"],
            "safety_car": TRACKS[track_id]["safety_car"],
            "others": [{"stops": o["stops"], "plan": o["plan"], "fastest": o["fastest"],
                        "behind": round(o["mean"] - best["mean"], 1)} for o in options[1:]]}
