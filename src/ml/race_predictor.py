"""Race predictor: ranking models that compete for trust.

Several "experts" each give every driver a strength score from a few inputs known
before the start. The chance of winning is proportional to exp(score); second place is
the same contest among the remaining drivers, and so on (a Plackett-Luce model). Win
chances in a race therefore always add up to 100% and podium chances to 300%.

After every race, each expert is scored on the chance it gave to the real podium.
Experts that did badly lose trust, and the final score is the trust-weighted average.
A separate model, trained on complete finishing orders, ranks everyone below the top three.

Race format:
    {"year": 2026, "round": 1, "entries": [
        {"driver": "russell", "constructor": "mercedes", "grid": 1, "position": 1,
         "finished": True, "gap": 0.0, "long_run": -0.4}]}
A grid of 0 means a pit-lane start. "position" and "finished" are only needed for
training. Optional: "gap" is the best qualifying lap in percent behind the fastest,
"long_run" is practice race pace in percent against the field, and "wet" is the share of
the race expected on rain tires (the same for every driver; 0 when dry or unknown).

Rain changes three things. A driver's record in earlier wet races moves their score,
the starting grid can count for less, and every chance is pulled towards even, since
rain mixes up the order. How far is learned from earlier wet races ("calm"). Nothing
changes in a dry race.
"""

import numpy as np
from scipy.optimize import minimize, minimize_scalar

MODEL_VERSION = "trust-2"
MIN_RACES = 10
TRUST_FROM = 20         # races before the experts start being compared

# Teams that were renamed keep their history.
TEAM_LINEAGE = {"alphatauri": "rb", "alfa": "audi", "sauber": "audi"}

HISTORY_RACES = 20      # races remembered per driver and team
FORM_DECAY = 0.88       # weight of each race relative to the one after it
HALF_LIFE = 60          # a training race this many races old counts half
REGULARISATION = 1.0
LEARNING_RATE = 0.3     # how quickly trust moves between experts

WET_RACE = 0.2          # share of laps on rain tires that makes a race count as wet
WET_PRIOR = 4           # wet races of average skill assumed for every driver

RAIN = ("wet_skill", "wet_grid")
EXPERTS = {
    "form": ("grid", "driver", "team", "grid_form", *RAIN),
    "clean": ("grid", "clean_driver", "clean_team", "grid_form", *RAIN),
    "practice": ("grid", "driver", "team", "grid_form", "long_run", *RAIN),
    "qualifying": ("grid", "gap", "gap_driver", "gap_team", "driver", "team", "long_run", *RAIN),
}
ORDER = ("grid", "driver", "team", "grid_form", "long_run", "gap", *RAIN)
FROM_GRID = {"grid", "gap", "wet_grid"}     # unknown before qualifying


class RacePredictor:
    def __init__(self):
        self.trained_through = None
        self._reset()

    def _reset(self):
        self.history = {}
        self.losses = dict.fromkeys(EXPERTS, 0.0)
        self.wet_races, self.calm = [], 0.0
        self._models, self._starts = {}, {}

    # ---------------------------------------------------------------- features

    @staticmethod
    def _team(constructor):
        return TEAM_LINEAGE.get(constructor, constructor)

    @staticmethod
    def grid_order(entries):
        """Unique slots 1..n. Pit-lane starters (grid 0) line up at the back."""
        keys = [e["grid"] if e["grid"] and e["grid"] > 0 else 1000 for e in entries]
        slots = np.empty(len(entries))
        slots[np.argsort(keys, kind="stable")] = np.arange(1, len(entries) + 1)
        return slots

    @staticmethod
    def _gaps(entries):
        """Qualifying gaps, capped at 4%. Drivers without a time count as the slowest."""
        known = [min(4.0, e["gap"]) for e in entries if e.get("gap") is not None]
        worst = max(known, default=3.0)
        return np.array([worst if e.get("gap") is None else min(4.0, e["gap"]) for e in entries])

    def _average(self, name, key, default):
        recent = self.history.get((name, key), [])[-HISTORY_RACES:]
        if not recent:
            return default
        weights = FORM_DECAY ** np.arange(len(recent))[::-1]
        return float(np.dot(weights, recent) / weights.sum())

    def _features(self, entries):
        """Input name -> one value per driver, using only the history collected so far."""
        n, out = len(entries), {}
        # New teams start in the lower midfield; new drivers at their team's level.
        for name, default in (("", 0.75 * n), ("clean_", 0.6 * n), ("gap_", 2.0)):
            team = [self._average(f"{name}team", self._team(e["constructor"]), default)
                    for e in entries]
            out[f"{name}team"] = team
            out[f"{name}driver"] = [self._average(f"{name}driver", e["driver"], t)
                                    for e, t in zip(entries, team)]
        out["grid_form"] = [self._average("grid", e["driver"], t)
                            for e, t in zip(entries, out["team"])]
        out = {k: np.array(v) if k.startswith("gap_") else np.log(v) for k, v in out.items()}
        wet = out["wet"] = max((e.get("wet") or 0.0 for e in entries), default=0.0)
        out["wet_skill"] = wet * np.array([self._wet_skill(e["driver"]) for e in entries])
        if all(e.get("grid") is not None for e in entries):
            out["grid"] = np.log(self.grid_order(entries))
            out["wet_grid"] = wet * out["grid"]
        out["gap"] = self._gaps(entries)
        runs = np.array([np.nan if e.get("long_run") is None else e["long_run"]
                         for e in entries], float)
        if (~np.isnan(runs)).sum() >= 8:
            out["long_run"] = np.nan_to_num(np.clip(runs - np.nanmedian(runs), -2, 2))
        else:
            out["long_run"] = np.zeros(n)
        return out

    def _wet_skill(self, driver):
        """Places gained in earlier wet races on what form promised, on a log scale.

        Few races are wet, so the average is pulled towards zero (WET_PRIOR).
        """
        record = self.history.get(("wet", driver), [])
        return -sum(record) / (len(record) + WET_PRIOR)

    def _remember(self, entries, features=None):
        teams = {}
        if features is not None and max(e.get("wet") or 0 for e in entries) >= WET_RACE:
            for e, form in zip(entries, features["clean_driver"]):
                if e.get("finished", True):
                    self.history.setdefault(("wet", e["driver"]), []).append(
                        float(np.log(e["position"]) - form))

        def add(name, entry, value, team_too=True):
            self.history.setdefault((f"{name}driver" if team_too else name, entry["driver"]),
                                    []).append(float(value))
            if team_too:
                teams.setdefault((f"{name}team", self._team(entry["constructor"])),
                                 []).append(value)
        for e, slot, gap in zip(entries, self.grid_order(entries), self._gaps(entries)):
            add("", e, e["position"])
            add("gap_", e, gap)
            add("grid", e, slot, team_too=False)
            if e.get("finished", True):         # a breakdown says little about speed
                add("clean_", e, e["position"])
        for key, values in teams.items():
            self.history.setdefault(key, []).append(float(np.mean(values)))

    # ---------------------------------------------------------------- training

    @staticmethod
    def _validate(entries, need_position=False):
        if len(entries) < 3:
            raise ValueError("A race needs at least three drivers.")
        if len({e["driver"] for e in entries}) != len(entries):
            raise ValueError("A driver is listed twice.")
        if need_position and any(not e.get("position") for e in entries):
            raise ValueError("Training races need a finishing position for every driver.")

    def train(self, races):
        """Learn from past races, including how much to trust each expert."""
        for _ in self.walk(races, len(races)):
            pass
        return self

    def walk(self, races, first, weather_known=False):
        """Yield (race, prediction) from race number `first`, each from earlier races only.

        The predictions do not know how wet the race turned out, unless weather_known
        (a test of the rain inputs). Afterwards the model has learned from all the races.
        """
        races = sorted(races, key=lambda r: (r["year"], r["round"]))
        if len(races) < MIN_RACES:
            raise ValueError(f"At least {MIN_RACES} races are required, got {len(races)}.")
        self._reset()
        examples = []
        for i, race in enumerate(races):
            entries = race["entries"]
            self._validate(entries, need_position=True)
            features = self._features(entries)
            order = np.argsort([e["position"] for e in entries])
            if i >= max(MIN_RACES, min(first, TRUST_FROM)):
                self._fit(examples, with_grid=True, everything=i >= first)
                if i >= first:
                    hidden = ("position", "finished") + (() if weather_known else ("wet",))
                    known = [{k: v for k, v in e.items() if k not in hidden} for e in entries]
                    yield race, self._predict(known, features if weather_known
                                              else self._features(known))
                if i >= TRUST_FROM:
                    wet = features["wet"]
                    if wet >= WET_RACE:
                        blended = sum(share * self._score(name, features)
                                      for name, share in self.trust().items())
                        self.wet_races.append((blended[order], wet))
                        self.calm = _fit_calm(self.wet_races)
                    for name in EXPERTS:
                        self.losses[name] += _podium_loss(self._score(name, features)[order])
            examples.append((features, order))
            # History is updated after the features, so no race sees its own result.
            self._remember(entries, features)
        for with_grid in (True, False):
            self._fit(examples, with_grid, everything=True)
        self.trained_through = (races[-1]["year"], races[-1]["round"])

    def _fit(self, examples, with_grid, everything):
        jobs = {**{name: (inputs, 3) for name, inputs in EXPERTS.items()},
                **({"order": (ORDER, 99)} if everything else {})}
        for name, (inputs, places) in jobs.items():
            inputs = [f for f in inputs if with_grid or f not in FROM_GRID]
            key = (name, with_grid)
            self._models[key] = (inputs, *_fit(
                [np.column_stack([x[f] for f in inputs])[order] for x, order in examples],
                places, self._starts.get(key)))
            self._starts[key] = self._models[key][-1]

    # -------------------------------------------------------------- prediction

    def trust(self):
        """Current share of trust per expert, adding up to 1."""
        loss = np.array([self.losses[name] for name in EXPERTS])
        weights = np.exp(-LEARNING_RATE * (loss - loss.min()))
        return dict(zip(EXPERTS, (weights / weights.sum()).tolist()))

    def _score(self, name, features):
        inputs, mean, spread, beta = self._models[name, "grid" in features]
        score = (np.column_stack([features[f] for f in inputs]) - mean) / spread @ beta
        return np.log(_softmax(score))

    def predict(self, entries, race=None):
        """Predicted order with win and podium chances.

        If no entry has a grid slot, models that ignore qualifying are used.
        Pass race=(year, round) to guarantee the model has not seen that race.
        """
        if not self._models or not self.trained_through:
            raise ValueError("Train the model before making predictions.")
        if race and self.trained_through >= tuple(race):
            raise ValueError("This model was trained on the race it is asked to predict.")
        self._validate(entries)
        known = [e.get("grid") is not None for e in entries]
        if any(known) and not all(known):
            raise ValueError("Give a grid slot for every driver or for none.")
        return self._predict(entries, self._features(entries))

    def _predict(self, entries, features):
        score = sum(share * self._score(name, features) for name, share in self.trust().items())
        score = score / (1 + self.calm * features["wet"])
        win, podium = finish_chances(score)
        front = np.argsort(-score, kind="stable")[:3].tolist()
        rest = [i for i in np.argsort(-self._score("order", features), kind="stable").tolist()
                if i not in front]
        return [{"driver": entries[i]["driver"], "constructor": entries[i]["constructor"],
                 "grid": entries[i].get("grid"), "predicted": place,
                 "win": float(win[i]), "podium": float(podium[i])}
                for place, i in enumerate(front + rest, 1)]


def _fit(races, places, start=None):
    """Weights that make the real finishing orders most likely. Rows are in that order."""
    stacked = np.vstack(races)
    mean, spread = stacked.mean(axis=0), stacked.std(axis=0)
    spread[spread < 1e-9] = 1.0
    longest, inputs = max(map(len, races)), stacked.shape[1]
    places = min(places, min(map(len, races)) - 1)
    x, there = np.zeros((len(races), longest, inputs)), np.zeros((len(races), longest), bool)
    for i, race in enumerate(races):
        x[i, :len(race)] = (race - mean) / spread
        there[i, :len(race)] = True
    recent = 0.5 ** (np.arange(len(races), 0, -1) / HALF_LIFE)
    # Lower places depend more on chance, so they count half.
    weight = recent[:, None] * np.where(np.arange(places) < 3, 1.0, 0.5)

    def loss(beta):
        score = np.where(there, x @ beta, -1e9)
        score -= score.max(axis=1, keepdims=True)
        e = np.exp(score)
        left = np.cumsum(e[:, ::-1], axis=1)[:, ::-1][:, :places]
        pull = np.cumsum((e[..., None] * x)[:, ::-1], axis=1)[:, ::-1][:, :places]
        value = REGULARISATION * beta @ beta - (weight * (score[:, :places] - np.log(left))).sum()
        gradient = 2 * REGULARISATION * beta - (
            weight[..., None] * (x[:, :places] - pull / left[..., None])).sum(axis=(0, 1))
        return value, gradient

    begin = np.zeros(inputs) if start is None else start
    return mean, spread, minimize(loss, begin, jac=True, method="L-BFGS-B").x


def _fit_calm(wet_races):
    """How far rain pulls chances towards even: scores are divided by 1 + calm * wet."""
    def loss(calm):
        return sum(_podium_loss(score / (1 + calm * wet)) for score, wet in wet_races)
    return float(minimize_scalar(loss, bounds=(0.0, 4.0), method="bounded").x)


def _podium_loss(score):
    """Surprise at the real podium. The scores are in finishing order."""
    return -sum(float(np.log(_softmax(score[place:])[0])) for place in range(3))


def _softmax(score):
    e = np.exp(score - score.max())
    return e / e.sum()


def finish_chances(score):
    """Exact chance of winning and of a top-three finish for every driver."""
    p = _softmax(np.asarray(score, dtype=float))
    n = len(p)
    podium = p.copy()
    for a in range(n):
        second = p[a] * p / (1 - p[a])
        second[a] = 0
        podium += second
        for b in range(n):
            if b != a:
                third = second[b] * p / (1 - p[a] - p[b])
                third[[a, b]] = 0
                podium += third
    return p, podium
