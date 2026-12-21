# F1 Insights

A web app with Formula 1 results, standings, driver pages and race predictions.
People can sign up, follow drivers and pick a favorite, whose team color then themes the app.

## Games

- **Strategy race:** choose tires and pit stops for the track of the day, then race every
  other fan and up to five AI strategists. One shared race a day, with a replay. Quick races
  on 24 tracks can be played any time without an account.
- **Podium picks:** call the top three of the next race.
- **Rewind:** a mystery race from the past, new every day. Guess the podium from the grid
  and try to beat the prediction model.
- **Grid simulator:** rearrange the starting grid and see how the chances change.
- **Leaderboards** for strategy races and Rewind (monthly) and race picks. Days change at
  midnight UTC.

## Add photos and videos

Drop files into `media/`. `media/README.md` lists the names, sizes and what is allowed.

## Run it

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python -m src

Then open http://127.0.0.1:8000. The first start downloads every season since 2021,
which takes about five minutes. The current season shows up within the first minute
and predictions appear at the end. After that the app updates itself in the background:
twice a day, and every 15 minutes while a qualifying or race result is due.

| Command | What it does |
|---|---|
| `python -m src` | Run the app |
| `python -m src sync` | Download everything again now |
| `python -m src check` | List any differences between results and official standings |
| `python -m pytest` | Run the tests (install `requirements-dev.txt` first) |

## Where things are

| File | Purpose |
|---|---|
| `src/ml/race_predictor.py` | The prediction model |
| `src/predictions.py` | Predicts each race from earlier races only, and keeps score |
| `src/strategy.py` | The strategy race engine and the AI strategists |
| `src/strategy_tracks.json` | Tire wear, pit and safety car numbers per track |
| `tools/calibrate_strategy.py` | Rebuilds those numbers from OpenF1 lap data |
| `src/games.py` | Daily races, Rewind and leaderboards |
| `src/media.py` | Finds the photos and videos in `media/` |
| `src/sync.py` | Downloads and checks data from the Jolpica F1 API |
| `src/auth.py` | Accounts, sessions and password recovery |
| `src/app.py` | Web server and API |
| `src/web/` | The pages people see |
| `data/app.db` | All data, **including user accounts**. Back this up. |

## How good are the predictions?

Tested on the 71 races from 2024 to 2026, each predicted only from earlier races:

| | Model | Everyone finishes where they start |
|---|---|---|
| Winner picked | 57.7% | 59.2% |
| Podium drivers found | 67.6% | 67.1% |
| Average miss per driver | 3.09 places | 3.18 places |

The model design was chosen by comparing options on these same races, so expect
slightly weaker results on new ones.

## How real are the strategy races?

Tire wear, pit stop times and safety car rates are fitted to 77,983 laps from 85 dry
races since 2023. The race itself is a simplification: every car is equally fast, cars do
not hold each other up and it never rains.

## Before putting it online

1. Serve it over HTTPS behind a reverse proxy, and set `F1_SECURE_COOKIES=1`.
   Keep the original `Host` header, or logins will be refused. Set
   `FORWARDED_ALLOW_IPS` to the proxy's address so login limits apply per visitor.
2. Run a single process. The updater and login limits live inside it.
3. Back up `data/app.db`.
4. The F1 and OpenF1 data is licensed for **non-commercial use** (CC BY-NC-SA 4.0). To charge
   money or run ads, get permission first: admin@jolpi.ca. The app is free for F1 fans.
5. "F1" is a trademark. Get advice on the name before a public launch.

Other settings: `F1_HOST`, `F1_PORT`, `F1_DB_PATH`, `F1_MEDIA_PATH`, `F1_FIRST_SEASON`.

## Earlier version

`streamlit/` holds the original Streamlit dashboard, with telemetry, strategy and
fantasy tools. It is separate from this app and has its own README and requirements.

## License

The code is MIT licensed (see `LICENSE`). Race data is from
[Jolpica F1](https://github.com/jolpica/jolpica-f1) under CC BY-NC-SA 4.0, and so is
the lap data from [OpenF1](https://openf1.org). Track outlines are from
[f1-circuits](https://github.com/bacinger/f1-circuits) (MIT). The
Archivo font is under the SIL Open Font License. Files in `media/` keep their own licenses. This is an unofficial fan project,
not associated with Formula 1.
