"""Real races retold: lap-by-lap replays, "what if" strategies and pit wall report cards."""

import random
import re
from collections import defaultdict
from functools import lru_cache

import numpy as np
from scipy.stats import rankdata

from . import config, db, insights, strategy

# Real gaps between teammates on different strategies show about this share of what
# the tire and pit figures predict on paper. Traffic eats the rest. NOISE is the usual
# unexplained difference, in seconds, for a completely different strategy. See the README.
REAL_SHARE, SHARE_ERROR, NOISE = 0.68, 0.12, 14.0
LONGEST = 1.25              # stints this much beyond a tire's normal life have no evidence


def _results(season, round_):
    return {r["driver_id"]: r for r in db.rows(
        "SELECT * FROM results WHERE season=? AND round=? AND kind='race' ORDER BY position",
        (season, round_))}


def _load(season, round_):
    data = insights.race(season, round_)
    results = _results(season, round_)
    if not data or not results:
        return None
    clock = {d: np.cumsum([t or data["middle"].get(n, data["lap"])
                           for n, t in enumerate(car["laps"], 1)]).tolist()
             for d, car in data["cars"].items() if car["laps"] and d in results}
    return {**data, "clock": clock, "results": results,
            "cars": {d: c for d, c in data["cars"].items() if d in clock}}


# --------------------------------------------------------------------- replay

def replay(season, round_, name):
    """Everything needed to watch a race, with a commentary. name(driver_id) -> str."""
    data = _load(season, round_)
    if not data:
        return None
    cars, clock, results = data["cars"], data["clock"], data["results"]
    order = _order(data)
    drivers = [{"id": d, "grid": results[d]["grid"], "clock": [round(t, 1) for t in clock[d]],
                "stints": cars[d]["stints"], "finished": results[d]["position_text"].isdigit(),
                "places": [order[n].get(d) for n in range(1, len(clock[d]) + 1)]}
               for d in results if d in cars]
    return {"laps": data["laps"], "drivers": drivers,
            "slow": _slow_spells(data), "moments": moments(data, order, name)}


def _order(data):
    """{lap: {driver: place}} from the timing system, or from lap times where it is missing."""
    out = {}
    for n in range(1, data["laps"] + 1):
        running = [d for d, c in data["clock"].items() if len(c) >= n]
        official = {d: next(iter((data["cars"][d].get("places") or [])[n - 1:n]), None)
                    for d in running}
        good = all(official.values()) and len(set(official.values())) == len(official)
        ranked = sorted(running, key=lambda d: official[d] if good else data["clock"][d][n - 1])
        out[n] = {d: i for i, d in enumerate(ranked, 1)}
    return out


def _slow_spells(data):
    """[(kind, first lap, last lap)] of safety cars and red flags."""
    spells, active = [], {}
    for e in data["events"]:
        if e["kind"] == "RED":
            spells.append(("RED", e["lap"], e["lap"]))
        elif e["kind"] in ("SC", "VSC"):
            if e["on"]:
                active.setdefault(e["kind"], e["lap"])
            elif e["kind"] in active:
                spells.append((e["kind"], active.pop(e["kind"]), e["lap"]))
    # Without an end message, assume a usual length.
    spells += [(k, first, min(data["laps"], first + (4 if k == "SC" else 1)))
               for k, first in active.items()]
    return sorted(spells, key=lambda s: s[1])


def moments(data, order, name):
    """The race told in sentences: [{lap, kind, text}]."""
    cars, results, laps, out = data["cars"], data["results"], data["laps"], []

    def say(lap, kind, text, weight):
        out.append({"lap": max(1, min(lap, laps)), "kind": kind, "text": text, "weight": weight})
    stops = {d: {p["lap"] for p in c["pits"] if p["lap"] > 1} for d, c in cars.items()}
    slow = {n for _, a, b in _slow_spells(data) for n in range(a, b + 1)}

    def pitted(driver, lap):
        return bool(stops[driver] & {lap - 1, lap, lap + 1})

    for e in data["events"]:
        if e["kind"] == "PENALTY":
            if e.get("driver") in results:
                say(e["lap"], "penalty", f"{name(e['driver'])} gets a {e['text']}", 2)
        elif e["on"]:
            text, weight = {
                "SC": ("Safety car. The field bunches up and pit stops get cheaper", 5),
                "VSC": ("Virtual safety car. Everyone has to slow down", 3),
                "RED": ("Red flag. The race stops, and teams may change tires for free", 6),
            }[e["kind"]]
            say(e["lap"], "flag", text, weight)

    # The start
    leader = min(order[1], key=order[1].get)
    grid = {d: r["grid"] or 99 for d, r in results.items()}
    pole = min(grid, key=grid.get)
    if leader != pole:
        say(1, "lead", f"{name(leader)} takes the lead from {name(pole)} on the first lap", 5)
    gain, flyer = max((grid[d] - p, d) for d, p in order[1].items() if grid[d] < 50)
    if gain >= 4:
        say(1, "move", f"Flying start: {name(flyer)} gains {gain} places on lap 1", 2)

    # Changes of leader and moves into second and third
    def holds(driver, lap, place, more):
        return all(lap + i > laps or order[lap + i].get(driver, 99) <= place for i in range(more))
    for n in range(2, laps + 1):
        now, before = order[n], order[n - 1]
        leader, old = min(now, key=now.get), min(before, key=before.get)
        if leader != old and holds(leader, n, 1, 2):
            if old not in now:
                say(n, "lead", f"{name(leader)} inherits the lead", 5)
            elif pitted(old, n):
                say(n, "lead", f"{name(leader)} leads as {name(old)} pits", 2)
            else:
                say(n, "lead", f"{name(leader)} passes {name(old)} for the lead", 6)
        for place, word in ((2, "second"), (3, "third")):
            new = next((d for d, p in now.items() if p == place), None)
            lost = next((d for d, p in before.items() if p == place), None)
            if (new != lost and lost in now and before.get(new) == place + 1
                    and now[lost] == place + 1 and n not in slow
                    and not pitted(new, n) and not pitted(lost, n) and holds(new, n, place, 3)):
                say(n, "move", f"{name(new)} takes {word} from {name(lost)}", 4)

    # Undercuts: stopping first and coming out ahead
    for b in cars:
        for lap_b in stops[b]:
            for a in cars:
                lap_a = next((x for x in sorted(stops[a]) if 1 <= lap_b - x <= 5 and x > 2), None)
                if a == b or lap_a is None or slow & set(range(lap_a - 1, lap_b + 2)):
                    continue
                before, after = order.get(lap_a - 1, {}), order.get(min(laps, lap_b + 2), {})
                if not {a, b} <= before.keys() & after.keys():
                    continue
                gap = data["clock"][a][lap_a - 2] - data["clock"][b][lap_a - 2]
                if (0 < before[a] - before[b] <= 2 and after[a] < after[b] and before[a] <= 10
                        and 0 < gap < 5):
                    early = lap_b - lap_a
                    say(lap_b + 1, "pit", f"Undercut: {name(a)} stopped {early} "
                        f"lap{'s' * (early > 1)} before {name(b)} and is now ahead", 4)

    for d, r in results.items():
        if r["position_text"] == "R":
            ran = len(cars[d]["laps"]) if d in cars else 0
            place = order.get(ran, {}).get(d)
            say(ran or 1, "out", f"{name(d)} is out" + (f" while in P{place}" if place else ""),
                5 if place and place <= 3 else 3)
    winner = next(iter(results))
    start = results[winner]["grid"]
    say(laps, "finish", f"{name(winner)} wins the race from "
        + (f"P{start} on the grid" if start else "the pit lane"), 9)

    # A busy lap keeps only its biggest stories.
    kept = []
    for n in sorted({m["lap"] for m in out}):
        here = sorted((m for m in out if m["lap"] == n), key=lambda m: -m["weight"])[:4]
        kept += sorted(here, key=lambda m: m["kind"] == "finish")
    return [{k: m[k] for k in ("lap", "kind", "text")} for m in kept]


# -------------------------------------------------------------- action rating

@lru_cache(maxsize=512)
def _action(_path, season, round_, _loaded_at):
    """(passes on track in the top ten, changes of leader on track, winning margin)."""
    data = _load(season, round_)
    if not data or not data["events"]:
        return None
    order, gaps = _order(data), _gaps(data)
    if len(gaps) < 2:
        return None
    slow = {n for _, a, b in _slow_spells(data) for n in range(a, b + 1)}
    pits = {(d, p["lap"] + i) for d, c in data["cars"].items() for p in c["pits"] for i in (0, 1)}
    passes = leads = 0
    for n in range(2, data["laps"] + 1):
        if n in slow:
            continue
        before, now = order[n - 1], order[n]
        here = [d for d in now if d in before and (d, n) not in pits]
        for a in here:
            for b in here:
                if before[a] > before[b] and now[a] < now[b] and now[a] <= 10:
                    passes += 1
                    leads += now[a] == 1
    return passes, leads, sorted(gaps.values())[1]


def ratings():
    """{(season, round): 0 to 10}. How eventful each race was next to all the others.

    It says nothing about who did what, so it is safe to show before a replay.
    """
    found = {(r["season"], r["round"]): _action(str(config.DB_PATH), *r.values()) for r in db.rows(
        "SELECT season, round, loaded_at FROM lap_sessions WHERE name='Race'")}
    found = {k: v for k, v in found.items() if v}
    if len(found) < 10:
        return {}
    keys = list(found)
    ranks = [rankdata([found[k][i] * sign for k in keys]) / len(keys)
             for i, sign in ((0, 1), (1, 1), (2, -1))]
    total = rankdata(0.5 * ranks[0] + 0.25 * ranks[1] + 0.25 * ranks[2]) / len(keys)
    return {k: round(10 * float(t), 1) for k, t in zip(keys, total)}


# --------------------------------------------------------------------- what if

def _problem(data, track):
    if not data:
        return "There is no lap data for this race. It starts in 2023."
    if track not in strategy.TRACKS:
        return "We do not have tire figures for this track."
    if data["wet"]:
        return "It rained in this race, and our tire figures only cover dry tires."
    if any(e["kind"] == "RED" for e in data["events"]):
        return "This race was stopped by a red flag, which gave everyone free tire changes."
    return None


def _slow_laps(data):
    return frozenset(n for n, t in data["middle"].items() if n > 1 and t > 1.15 * data["lap"])


def _stop_cost(track, lap, slow):
    cheap = lap in slow or lap + 1 in slow
    return strategy.TRACKS[track]["pit"] * (strategy.DATA["safety_car_stop"] if cheap else 1)


def _paper_cost(track, stints, slow):
    """Seconds a strategy costs on paper: tires plus pit stops."""
    total = sum(_stop_cost(track, s["from"] - 1, slow) for s in stints[1:])
    for s in stints:
        tire, age = strategy.TRACKS[track]["tires"][s["tire"]], s["age"]
        for n in range(s["from"], s["to"] + 1):
            if n in slow:
                age += 0.4
            else:
                total += tire["offset"] + tire["wear"] * age
                age += 1
    return total


def _longest(track, data):
    """Longest believable stint per tire. Beyond that there is no evidence."""
    out = {}
    for tire in strategy.TIRES:
        real = [s["to"] - s["from"] + 1 for c in data["cars"].values() for s in c["stints"]
                if s["tire"] == tire]
        usual = round(LONGEST * strategy.TRACKS[track]["tires"][tire]["life"])
        out[tire] = min(data["laps"] - 1, max([usual, *real]))
    return out


def _gaps(data):
    """{driver: seconds behind the winner}, official where published."""
    winner, last, out = next(iter(data["results"])), 0.0, {}
    if winner not in data["clock"]:
        return {}
    for d, r in data["results"].items():
        if not r["position_text"].isdigit() or d not in data["clock"]:
            continue
        shown = re.fullmatch(r"\+(?:(\d+):)?([\d.]+)", r["time"] or "")
        if d == winner:
            out[d] = 0.0
            continue
        if shown:
            gap = 60 * int(shown[1] or 0) + float(shown[2])
        else:                           # lapped: what the missing laps would have taken
            missing = data["laps"] - len(data["clock"][d])
            gap = (data["clock"][d][-1] + missing * data["lap"] * 1.02
                   - data["clock"][winner][-1])
        last = out[d] = max(gap, last + 0.1)
    return out


def _playable(car, laps):
    s = car["stints"]
    return (len(s) > 1 and all(x["tire"] in strategy.TIRES for x in s) and s[0]["from"] == 1
            and s[-1]["to"] >= laps - 3
            and all(b["from"] == a["to"] + 1 for a, b in zip(s, s[1:])))


def what_if_info(season, round_, track):
    data = _load(season, round_)
    problem = _problem(data, track)
    if problem:
        return {"problem": problem}
    gaps = _gaps(data)
    drivers = [{"id": d, "place": data["results"][d]["position"],
                "grid": data["results"][d]["grid"], "gap": round(gaps[d], 1),
                "plan": _plan(data["cars"][d]["stints"])}
               for d in gaps if _playable(data["cars"][d], data["laps"])]
    if not drivers:
        return {"problem": "The tire data for this race is incomplete."}
    return {"problem": None, "laps": data["laps"], "drivers": drivers,
            "slow": sorted(_slow_laps(data)), "longest": _longest(track, data),
            "tires": strategy.TRACKS[track]["tires"], "pit": strategy.TRACKS[track]["pit"]}


def _plan(stints):
    return {"start": stints[0]["tire"],
            "stops": [{"lap": a["to"], "tire": b["tire"]} for a, b in zip(stints, stints[1:])]}


def _stints(plan, laps):
    ends = [0, *(s["lap"] for s in plan["stops"]), laps]
    tires = [plan["start"], *(s["tire"] for s in plan["stops"])]
    return [{"tire": t, "from": a + 1, "to": b, "age": 0} for t, a, b in zip(tires, ends, ends[1:])]


def what_if(season, round_, track, driver, plan):
    """Where a driver would probably have finished with other pit stops."""
    data = _load(season, round_)
    problem = _problem(data, track)
    if problem:
        raise ValueError(problem)
    gaps, laps = _gaps(data), data["laps"]
    if driver not in gaps or not _playable(data["cars"][driver], laps):
        raise ValueError("Choose a driver who finished this race.")
    numbers = [s["lap"] for s in plan["stops"]]
    if any(t not in strategy.TIRES for t in (plan["start"], *(s["tire"] for s in plan["stops"]))):
        raise ValueError("Choose soft, medium or hard tires.")
    if not 1 <= len(numbers) <= 5 or numbers != sorted(set(numbers)) or not (
            1 <= numbers[0] and numbers[-1] < laps):
        raise ValueError(f"Plan 1 to 5 pit stops on different laps from 1 to {laps - 1}.")
    # The real strategy, run to the full distance so that both plans compare.
    real = data["cars"][driver]["stints"]
    real = [*real[:-1], {**real[-1], "to": laps}]
    stints, longest, slow = _stints(plan, laps), _longest(track, data), _slow_laps(data)
    unchanged = plan == _plan(real)
    if not unchanged:
        if len({s["tire"] for s in stints}) < 2:
            raise ValueError("The rules require at least two different tires in a dry race.")
        for s in stints:
            if s["to"] - s["from"] + 1 > longest[s["tire"]]:
                raise ValueError(f"Nobody runs {s['tire'].lower()}s that long here. "
                                 f"Keep them to {longest[s['tire']]} laps.")
    paper = _paper_cost(track, real, slow)
    best = _best_call(track, slow, laps, tuple(sorted(longest.items())))
    change = 0.0 if unchanged else _paper_cost(track, stints, slow) - paper
    ideal = _stints(best, laps)
    return {"driver": driver, "actual": data["results"][driver]["position"], "plan": plan,
            **_outcome(gaps, driver, change, 0 if unchanged else _different(real, stints)),
            "best": {"plan": best, **_outcome(gaps, driver, _paper_cost(track, ideal, slow) - paper,
                                              _different(real, ideal))}}


def _different(a, b):
    """How unlike two strategies are, from 0 to 1: the share of laps on another set of tires."""
    def fitted(stints):
        return [(s["tire"], n - s["from"] + s["age"]) for s in stints
                for n in range(s["from"], s["to"] + 1)]
    a, b = fitted(a), fitted(b)
    return sum(x[0] != y[0] or abs(x[1] - y[1]) > 1 for x, y in zip(a, b)) / len(a)


def _outcome(gaps, driver, paper, different):
    """Turn a paper time difference into a realistic one, with a range of places."""
    others = np.array([g for d, g in gaps.items() if d != driver])
    # The same random draws every time, so that comparing two plans is fair.
    rng, places = random.Random(1), []
    for _ in range(1000):
        share, noise = rng.gauss(REAL_SHARE, SHARE_ERROR), rng.gauss(0, NOISE) * different
        change = paper * share + noise
        places.append(1 + int((others < gaps[driver] + change).sum()))
    low, middle, high = np.percentile(places, [10, 50, 90])
    return {"seconds": round(paper * REAL_SHARE, 1), "place": round(middle), "from": round(low),
            "to": round(high), "win": sum(p == 1 for p in places) / 1000,
            "podium": sum(p <= 3 for p in places) / 1000}


@lru_cache(maxsize=256)
def _best_call(track, slow, laps, longest):
    """The best strategy with hindsight, knowing when the safety car came out."""
    tires, longest = strategy.TRACKS[track]["tires"], dict(longest)
    cost = {}                           # (tire, first lap) -> total after each further lap
    for tire in strategy.TIRES:
        for first in range(1, laps + 1):
            age, total, run = 0.0, 0.0, []
            for n in range(first, min(laps, first + longest[tire] - 1) + 1):
                if n in slow:
                    age += 0.4
                else:
                    total += tires[tire]["offset"] + tires[tire]["wear"] * age
                    age += 1
                run.append(total)
            cost[tire, first] = run
    states = {(n, frozenset([tire])): (c, ((n, tire),)) for tire in strategy.TIRES
              for n, c in enumerate(cost[tire, 1], 1) if n < laps}
    best = None
    for _ in range(4):
        following = {}
        for (done, used), (time, stints) in states.items():
            for tire in strategy.TIRES:
                now, start = used | {tire}, time + _stop_cost(track, done, slow)
                for n, c in enumerate(cost[tire, done + 1], done + 1):
                    value = start + c
                    if n == laps:
                        if len(now) > 1 and (best is None or value < best[0]):
                            best = (value, stints + ((laps, tire),))
                    elif (n, now) not in following or value < following[n, now][0]:
                        following[n, now] = (value, stints + ((n, tire),))
        states = following
    stints = best[1]
    return {"start": stints[0][1],
            "stops": [{"lap": a[0], "tire": b[1]} for a, b in zip(stints, stints[1:])]}


# ----------------------------------------------------------------- report card

def pit_wall(season):
    """How well each team stops, from real pit stops only. No model is involved."""
    lane, still, races = defaultdict(list), defaultdict(list), 0
    for r in db.rows("""SELECT DISTINCT round FROM results WHERE season=? AND kind='race'""",
                     (season,)):
        data = _load(season, r["round"])
        if not data:
            continue
        stops = {d: [p for p in c["pits"] if p["lane"] and p["lap"] > 1
                     and p["lane"] < insights.RED_FLAG] for d, c in data["cars"].items()}
        every = [p["lane"] for v in stops.values() for p in v]
        if len(every) < 5:
            continue
        races += 1
        usual = float(np.median(every))
        for d, v in stops.items():
            team = data["results"][d]["constructor_id"]
            lane[team] += [p["lane"] - usual for p in v]
            still[team] += [p["still"] for p in v if p["still"] and p["still"] < 30]
    teams = [{"team_id": t, "stops": len(v), "lane": round(float(np.median(v)), 2),
              "still": round(float(np.median(still[t])), 2) if len(still[t]) >= 5 else None,
              "slow": sum(x > 4 for x in v) / len(v)}
             for t, v in lane.items() if len(v) >= 5]
    return {"races": races, "teams": sorted(teams, key=lambda x: x["lane"])}
