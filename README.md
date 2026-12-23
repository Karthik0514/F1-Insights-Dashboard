# F1 Insights

A web app with Formula 1 results, standings, driver pages and race predictions.
People can sign up, follow drivers and pick a favorite, whose team color then themes the app.

## The race weekend and our AI

- **Race weekend** (home page): the predicted podium for the next race, the weather at the start
  and the pit strategy the AI would race, tested over 300 simulated races.
- **Rain:** forecasts appear about two weeks before a race. When rain is expected, the model weighs
  each driver's record in earlier wet races, lets the grid count for less and spreads its chances.
- **Our AI:** a page on what the AI does, what it takes into account, its record so far and
  what it cannot know.

## Relive: catch up without spoilers

- **Spoiler shield:** hides the newest result on every page, standings included, until you have
  watched the replay. The server leaves the data out, so nothing is merely covered up. The one
  exception is the replay you open yourself.
- **Race replay:** any race since 2023 at four speeds. Meet the starting grid, follow one driver,
  zoom in on their car, and watch it lap by lap with places, gaps, tires, safety cars and a
  written commentary. An action rating says how eventful it was, but not who won.
- **What if?** Change a driver's real tires and pit stops and see the likely finishing range, and
  the chance of beating each other driver. In wet races you can choose intermediates and full
  wets too, and see how wet each lap was.
- **Head to head:** where one driver won or lost time to another, which calls look wrong with
  hindsight, and whether a better strategy survives the rival's best answer.
- **Time machine:** the site as it was on any race morning since 2023. Go through a season race by race.
- **Pit stops** (on the Standings page): which teams really stop fastest.

## Games

- **Strategy race:** choose tires and pit stops for the track of the day, then race every
  other fan and up to five AI strategists. One shared race a day, with a replay. Quick races
  on 24 tracks can be played any time without an account.
- **Podium picks:** call the top three of the next race.
- **Rewind:** a mystery race from the past, new every day. Guess the podium from the grid
  and try to beat the prediction model.
- **Grid simulator:** rearrange the starting grid and see how the chances change.
- **Fan Playbook:** the best plan fans have raced at each track joins later races. If it
  proves faster than the AI Strategist's plan in simulated races, the AI adopts it.
- **Leaderboards** for strategy races and Rewind (monthly) and race picks. Days change at
  midnight UTC.

## Driver telemetry and strategy

Every driver page has a **Telemetry** tab (best qualifying laps of the newest season next
to any rival, plus season trends) and a **Strategy** tab (tires, pit laps and pace in every
race since 2023). Fans with a favorite get a **My driver** link in the menu. Race pages show
what every team did, and why the biggest prediction misses happened.

This data is downloaded from OpenF1 in the background, newest races first. The first time
takes about an hour because OpenF1 allows 30 requests a minute.

## Your private admin page

    .venv\Scripts\python -m src admin

This prints a long, secret address. Open it within 24 hours and choose a password. It shows
sign-ups, active fans, page views, fan favorites, leaderboards, the state of the model and
any errors. Lost the address or password? Run the command again: it makes a new address and
switches the old one off. Only hashes of the address and password are stored.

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
| `python -m src admin` | Create the private admin address |
| `python -m pytest` | Run the tests (install `requirements-dev.txt` first) |

## Where things are

| File | Purpose |
|---|---|
| `src/ml/race_predictor.py` | The prediction model |
| `src/predictions.py` | Predicts each race from earlier races only, and keeps score |
| `src/weather.py` | How wet past races were, and the forecast for the next one |
| `src/strategy.py` | The strategy race engine, the AI strategists and the recommended strategy |
| `src/strategy_tracks.json` | Tire wear, pit and safety car numbers per track |
| `tools/calibrate_strategy.py` | Rebuilds those numbers from OpenF1 lap data |
| `src/games.py` | Daily races, Rewind and leaderboards |
| `src/openf1.py` | Downloads practice, lap and telemetry data from OpenF1 |
| `src/insights.py` | Strategy trends, telemetry comparisons and reasons for misses |
| `src/replay.py` | Replays, commentary, what-ifs, action ratings and pit stop table |
| `src/admin.py` | The private admin page |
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
| Winner picked | 56.3% | 59.2% |
| Podium drivers found | 67.1% | 67.1% |
| Average miss per driver | 3.03 places | 3.18 places |

Four versions of the model compete, using recent form, form without breakdowns, practice
pace and qualifying gaps. After each race, those that rated the real podium highest gain
trust. Another model orders everyone below the top three.

These tests do not tell the model how wet a race turned out, so they do not show what a rain
forecast adds. How far rain spreads the chances is learned from only 12 wet races.

The design, before rain was added, was chosen on 2024 and 2025 only and then tested once on 2026.
On those unseen 23 races it matched the previous model's average miss (3.13 against 3.14 places) and winner
picks (65.2%), and its chances were slightly more accurate. Formula 1 has a lot of luck, so do not
expect any model to beat the starting grid by much.

## How real are the strategy races?

Tire wear, pit stop times and safety car rates are fitted to 77,983 laps from 85 dry
races since 2023. The race itself is a simplification: every car is equally fast, cars do
not hold each other up and it never rains.

## How far to trust the what-ifs

Your change is priced with the tire and pit stop figures above, then scaled to 68% (plus or minus 8),
the share seen in real gaps between teammates since 2023, after allowing for pace and grid slot. In 96 pairs
with very different strategies, the better one on paper really gained time in 71%. Rivals keep
their real race: traffic and reactions are not simulated. Red-flagged races are left out, and so are drivers
whose tire record does not match their visits to the pit lane (about one in ten).

In wet races, rain tires are priced lap by lap from the race's own lap times, allowing for each
driver's usual pace. Where everyone was on the same kind of tire, the other kind is assumed to have
been clearly slower. Rain races are less predictable, so the ranges are wider.

In a head to head, pit lane times are measured, the strategy part is the estimate above, and
"everything else" is what remains of the real gap. The lessons are the best single changes,
found with hindsight.

## Before putting it online

1. Serve it over HTTPS behind a reverse proxy, and set `F1_SECURE_COOKIES=1`.
   Keep the original `Host` header, or logins will be refused. Set
   `FORWARDED_ALLOW_IPS` to the proxy's address so login and request limits apply per visitor.
2. Run a single process. The updater and login limits live inside it.
3. Back up `data/app.db`.
4. The F1 and OpenF1 data is licensed for **non-commercial use** (CC BY-NC-SA 4.0). To charge
   money or run ads, get permission first: admin@jolpi.ca. The app is free for F1 fans.
5. "F1" is a trademark. Get advice on the name before a public launch.

Other settings: `F1_HOST`, `F1_PORT`, `F1_DB_PATH`, `F1_MEDIA_PATH`, `F1_LAP_DATA`, `F1_FIRST_SEASON`.

## Earlier version

`streamlit/` holds the original Streamlit dashboard, with telemetry, strategy and
fantasy tools. It is separate from this app and has its own README and requirements.

## License

The code is MIT licensed (see `LICENSE`). Race data is from
[Jolpica F1](https://github.com/jolpica/jolpica-f1) under CC BY-NC-SA 4.0, and so is
the lap data from [OpenF1](https://openf1.org). Weather forecasts are from
[Open-Meteo](https://open-meteo.com) (CC BY 4.0); only the circuit's location and the race
date are sent. Track outlines are from
[f1-circuits](https://github.com/bacinger/f1-circuits) (MIT). The
Archivo font is under the SIL Open Font License. Files in `media/` keep their own licenses. This is an unofficial fan project,
not associated with Formula 1.
