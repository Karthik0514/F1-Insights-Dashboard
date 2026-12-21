"""SQLite storage. One short-lived connection per operation."""

import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS races (
    season INTEGER, round INTEGER, name TEXT NOT NULL,
    circuit_id TEXT NOT NULL, circuit_name TEXT NOT NULL,
    locality TEXT, country TEXT, date TEXT NOT NULL, time TEXT,
    sessions TEXT NOT NULL DEFAULT '{}', PRIMARY KEY (season, round));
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
"""


def init():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)


@contextmanager
def connect():
    """Yield a connection; commit on success, roll back on error."""
    con = sqlite3.connect(config.DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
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
