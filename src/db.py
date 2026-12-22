"""SQLite storage. One short-lived connection per operation."""

import contextvars
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS races (
    season INTEGER, round INTEGER, name TEXT NOT NULL,
    circuit_id TEXT NOT NULL, circuit_name TEXT NOT NULL,
    locality TEXT, country TEXT, date TEXT NOT NULL, time TEXT,
    sessions TEXT NOT NULL DEFAULT '{}', lat REAL, lng REAL, PRIMARY KEY (season, round));
CREATE TABLE IF NOT EXISTS drivers (
    driver_id TEXT PRIMARY KEY, code TEXT, number TEXT,
    given_name TEXT, family_name TEXT, nationality TEXT, dob TEXT);
CREATE TABLE IF NOT EXISTS constructors (
    constructor_id TEXT PRIMARY KEY, name TEXT, nationality TEXT);
CREATE TABLE IF NOT EXISTS results (
    season INTEGER, round INTEGER, kind TEXT CHECK (kind IN ('race','sprint')),
    driver_id TEXT, constructor_id TEXT, number TEXT, grid INTEGER,
    position INTEGER NOT NULL, position_text TEXT, points REAL NOT NULL,
    laps INTEGER, status TEXT, time TEXT, fastest_lap INTEGER,
    PRIMARY KEY (season, round, kind, driver_id));
CREATE INDEX IF NOT EXISTS results_driver ON results (driver_id, season);
CREATE TABLE IF NOT EXISTS qualifying (
    season INTEGER, round INTEGER, driver_id TEXT, constructor_id TEXT,
    position INTEGER NOT NULL, q1 TEXT, q2 TEXT, q3 TEXT,
    PRIMARY KEY (season, round, driver_id));
CREATE TABLE IF NOT EXISTS standings (
    season INTEGER, kind TEXT CHECK (kind IN ('driver','constructor')),
    entity_id TEXT, position INTEGER, points REAL NOT NULL, wins INTEGER,
    PRIMARY KEY (season, kind, entity_id));
CREATE TABLE IF NOT EXISTS season_drivers (
    season INTEGER, driver_id TEXT, PRIMARY KEY (season, driver_id));
CREATE TABLE IF NOT EXISTS predictions (
    season INTEGER, round INTEGER, fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY (season, round));

CREATE TABLE IF NOT EXISTS lap_sessions (
    session_key INTEGER PRIMARY KEY, season INTEGER NOT NULL, round INTEGER NOT NULL,
    name TEXT NOT NULL, loaded_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS practice (
    season INTEGER, round INTEGER, session TEXT, driver_id TEXT,
    best REAL, long_run REAL, laps INTEGER NOT NULL,
    PRIMARY KEY (season, round, session, driver_id));
CREATE TABLE IF NOT EXISTS race_laps (
    season INTEGER, round INTEGER, driver_id TEXT, payload TEXT NOT NULL,
    PRIMARY KEY (season, round, driver_id));
CREATE TABLE IF NOT EXISTS race_events (
    season INTEGER, round INTEGER, payload TEXT NOT NULL, PRIMARY KEY (season, round));
CREATE TABLE IF NOT EXISTS telemetry (
    season INTEGER, round INTEGER, driver_id TEXT, payload TEXT NOT NULL,
    PRIMARY KEY (season, round, driver_id));
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
    recovery_hash TEXT NOT NULL, favorite_driver TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS follows (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    driver_id TEXT NOT NULL, PRIMARY KEY (user_id, driver_id));
CREATE TABLE IF NOT EXISTS picks (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    season INTEGER, round INTEGER, p1 TEXT NOT NULL, p2 TEXT NOT NULL,
    p3 TEXT NOT NULL, updated_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, season, round));

CREATE TABLE IF NOT EXISTS strategy_plans (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    track TEXT NOT NULL, plan TEXT NOT NULL, updated_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, track));
CREATE TABLE IF NOT EXISTS daily_entries (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL, track TEXT NOT NULL, plan TEXT NOT NULL,
    PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS daily_races (
    day TEXT PRIMARY KEY, track TEXT NOT NULL, conditions TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS daily_results (
    day TEXT NOT NULL REFERENCES daily_races(day), rank INTEGER NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, ai TEXT,
    plan TEXT NOT NULL, gap REAL NOT NULL, points INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS daily_results_day ON daily_results (day, rank);
CREATE TABLE IF NOT EXISTS rewinds (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL, season INTEGER NOT NULL, round INTEGER NOT NULL,
    p1 TEXT NOT NULL, p2 TEXT NOT NULL, p3 TEXT NOT NULL,
    points INTEGER NOT NULL, model_points INTEGER NOT NULL,
    PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS learned_plans (
    track TEXT PRIMARY KEY, plan TEXT NOT NULL, gain REAL NOT NULL, beats REAL NOT NULL,
    proven INTEGER NOT NULL, tried INTEGER NOT NULL, seen TEXT NOT NULL, learned_at INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS admin_sessions (
    token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS page_views (
    day TEXT, page TEXT, views INTEGER NOT NULL, PRIMARY KEY (day, page));
CREATE TABLE IF NOT EXISTS activity (
    day TEXT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (day, user_id));
"""


# The time machine and the spoiler shield. When set to (season, round, clock), every read
# sees the data as it was before that race: later results, standings and laps do not exist.
# The clock is the time to pretend it is, or None for the real time.
moment = contextvars.ContextVar("moment", default=None)


def now():
    """The current time, or the chosen morning in the time machine."""
    return (moment.get() or (0, 0, None))[2] or datetime.now(timezone.utc)


def _travel(con, season, round_):
    """Cover the race tables with temporary views that hide the future.

    SQLite looks up temporary names first, so every existing query is filtered without
    knowing about it. Standings are added up again from the results known by then.
    """
    s, r = int(season), int(round_)
    before = f"(season < {s} OR (season = {s} AND round < {r}))"
    by_now = f"(season < {s} OR (season = {s} AND round <= {r}))"
    totals = " UNION ALL ".join(f"""SELECT season, '{kind}' AS kind, {column} AS entity_id,
        SUM(points) AS points, SUM(kind='race' AND position=1) AS wins,
        SUM(kind='race' AND position=2) AS seconds, SUM(kind='race' AND position=3) AS thirds
        FROM temp.results WHERE season = {s} GROUP BY season, {column}"""
                                for kind, column in (("driver", "driver_id"),
                                                     ("constructor", "constructor_id")))
    filters = {"races": f"season <= {s}", "season_drivers": f"season <= {s}",
               "results": f"{before} OR (kind = 'sprint' AND {by_now})",
               "qualifying": by_now, "practice": by_now, "telemetry": by_now,
               "predictions": by_now, "race_laps": before, "race_events": before,
               "lap_sessions": f"{before} OR (name != 'Race' AND {by_now})"}
    for table, visible in filters.items():
        con.execute(f"CREATE TEMP VIEW {table} AS SELECT * FROM main.{table} WHERE {visible}")
    con.execute(f"""CREATE TEMP VIEW standings AS SELECT * FROM main.standings WHERE season < {s}
        UNION ALL SELECT season, kind, entity_id, ROW_NUMBER() OVER (PARTITION BY kind
            ORDER BY points DESC, wins DESC, seconds DESC, thirds DESC, entity_id), points, wins
        FROM ({totals})""")


def init():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        # Databases made before circuits had coordinates (used for weather forecasts).
        have = {r[1] for r in con.execute("PRAGMA table_info(races)")}
        for column in ("lat", "lng"):
            if column not in have:
                con.execute(f"ALTER TABLE races ADD COLUMN {column} REAL")


@contextmanager
def connect():
    """Yield a connection; commit on success, roll back on error."""
    con = sqlite3.connect(config.DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    if moment.get():
        _travel(con, *moment.get()[:2])
    try:
        with con:
            yield con
    finally:
        con.close()


def rows(sql, params=()):
    with connect() as con:
        return [dict(r) for r in con.execute(sql, params)]


def row(sql, params=()):
    found = rows(sql, params)
    return found[0] if found else None


def set_meta(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, str(value)))


def get_meta(key):
    found = row("SELECT value FROM meta WHERE key = ?", (key,))
    return found["value"] if found else None
