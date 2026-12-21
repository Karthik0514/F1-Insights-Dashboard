"""Race predictor: a Plackett-Luce ranking model.

Every driver gets a strength score from four inputs known before the start:
grid slot, recent driver results, recent team results and recent grid slots.
The chance of winning is proportional to exp(score); second place is the same
contest among the remaining drivers, and so on. Win chances in a race therefore
always add up to 100% and podium chances to 300%, and the predicted order always
agrees with the probabilities.

Race format:
    {"year": 2026, "round": 1, "entries": [
        {"driver": "russell", "constructor": "mercedes", "grid": 1, "position": 1}]}
A grid of 0 means a pit-lane start. "position" is only needed for training.
"""

import numpy as np
from scipy.optimize import minimize

MODEL_VERSION = "pl-1"
MIN_RACES = 10

# Teams that were renamed keep their history.
TEAM_LINEAGE = {"alphatauri": "rb", "alfa": "audi", "sauber": "audi"}

HISTORY_RACES = 20      # races remembered per driver and team
FORM_DECAY = 0.88       # weight of each race relative to the one after it
HALF_LIFE = 60          # a training race this many races old counts half
PLACES_LEARNED = 3      # learn who finishes 1st, 2nd and 3rd
REGULARISATION = 1.0


class RacePredictor:
    def __init__(self):
        self.trained_through = None
        self._reset()

    def _reset(self):
        self.driver_form, self.team_form, self.grid_form = {}, {}, {}
        self._models = {}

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
    def _average(values, default):
        if not values:
            return default
        recent = values[-HISTORY_RACES:]
        weights = FORM_DECAY ** np.arange(len(recent))[::-1]
        return float(np.dot(weights, recent) / weights.sum())

    def _features(self, entries, use_grid):
        """One row per driver, using only the history collected so far."""
        rows = []
        for e in entries:
            # New teams start in the lower midfield; new drivers at team level.
            team = self._average(self.team_form.get(self._team(e["constructor"])),
                                 0.75 * len(entries))
            rows.append([self._average(self.driver_form.get(e["driver"]), team), team,
                         self._average(self.grid_form.get(e["driver"]), team)])
        table = np.log(np.array(rows, dtype=float))
        if use_grid:
            table = np.column_stack([np.log(self.grid_order(entries)), table])
        return table

    def _remember(self, entries):
        teams = {}
        for e, slot in zip(entries, self.grid_order(entries)):
            self.driver_form.setdefault(e["driver"], []).append(e["position"])
            self.grid_form.setdefault(e["driver"], []).append(slot)
            teams.setdefault(self._team(e["constructor"]), []).append(e["position"])
        for team, positions in teams.items():
            self.team_form.setdefault(team, []).append(float(np.mean(positions)))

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
        races = sorted(races, key=lambda r: (r["year"], r["round"]))
        if len(races) < MIN_RACES:
            raise ValueError(f"At least {MIN_RACES} races are required, got {len(races)}.")
        self._reset()
        examples = {True: [], False: []}
        for race in races:
            entries = race["entries"]
            self._validate(entries, need_position=True)
            order = np.argsort([e["position"] for e in entries])
            for use_grid, collected in examples.items():
                collected.append(self._features(entries, use_grid)[order])
            # History is updated after the features, so no race sees its own result.
            self._remember(entries)
        self._models = {use_grid: self._fit(x) for use_grid, x in examples.items()}
        self.trained_through = (races[-1]["year"], races[-1]["round"])
        return self

    @staticmethod
    def _fit(races):
        stacked = np.vstack(races)
        mean, spread = stacked.mean(axis=0), stacked.std(axis=0)
        spread[spread == 0] = 1.0
        races = [(x - mean) / spread for x in races]
        weights = 0.5 ** (np.arange(len(races), 0, -1) / HALF_LIFE)

        def loss(beta):
            value = REGULARISATION * beta @ beta
            gradient = 2 * REGULARISATION * beta
            for x, weight in zip(races, weights):
                score = x @ beta
                for place in range(min(PLACES_LEARNED, len(x) - 1)):
                    p = _softmax(score[place:])
                    value -= weight * np.log(p[0])
                    gradient = gradient - weight * (x[place] - p @ x[place:])
            return value, gradient

        fit = minimize(loss, np.zeros(stacked.shape[1]), jac=True, method="L-BFGS-B")
        return mean, spread, fit.x

    # -------------------------------------------------------------- prediction

    def predict(self, entries, race=None):
        """Predicted order with win and podium chances.

        If no entry has a grid slot, a second model that ignores the grid is used.
        Pass race=(year, round) to guarantee the model has not seen that race.
        """
        if not self._models:
            raise ValueError("Train the model before making predictions.")
        if race and self.trained_through >= tuple(race):
            raise ValueError("This model was trained on the race it is asked to predict.")
        self._validate(entries)
        known = [e.get("grid") is not None for e in entries]
        if any(known) and not all(known):
            raise ValueError("Give a grid slot for every driver or for none.")

        use_grid = all(known)
        mean, spread, beta = self._models[use_grid]
        score = (self._features(entries, use_grid) - mean) / spread @ beta
        win, podium = finish_chances(score)
        ranked = sorted(range(len(entries)), key=lambda i: -score[i])
        return [{"driver": entries[i]["driver"], "constructor": entries[i]["constructor"],
                 "grid": entries[i].get("grid"), "predicted": place,
                 "win": float(win[i]), "podium": float(podium[i])}
                for place, i in enumerate(ranked, 1)]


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
