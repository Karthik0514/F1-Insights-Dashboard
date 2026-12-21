"""The owner's private dashboard.

It lives at a long random address that only the owner knows, and also needs a password.
Only hashes of the address, password and session are stored. `python -m src admin`
creates a new address; the owner then opens it and chooses the password.
"""

import collections
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from . import auth, config, db, games, openf1, predictions
from .auth import UserError

COOKIE = "f1_admin"
SETUP_HOURS = 24
SESSION_HOURS = 12
STARTED = time.time()
PAGES = {"home", "play", "strategy", "picks", "simulator", "leaderboards", "predictions",
         "races", "race", "standings", "drivers", "driver", "login", "signup", "reset",
         "account", "about", "relive", "replay", "whatif"}

attempts = auth.Throttle(5, 900)
all_attempts = auth.Throttle(40, 900)
errors = collections.deque(maxlen=30)       # recent crashes, newest last


def create():
    """Replace the private address. The old address, password and sessions stop working."""
    secret = secrets.token_urlsafe(32)
    with db.connect() as con:
        con.execute("DELETE FROM meta WHERE key='admin_password'")
        con.execute("DELETE FROM admin_sessions")
        db.set_meta(con, "admin_path", auth._sha(secret))
        db.set_meta(con, "admin_setup_until", int(time.time()) + SETUP_HOURS * 3600)
    return secret


def is_address(secret):
    stored = db.get_meta("admin_path")
    return bool(stored) and secrets.compare_digest(stored, auth._sha(secret))


def require_address(secret):
    if not is_address(secret):
        raise UserError("Not found.", 404)      # exactly what any unknown address says


def needs_setup():
    return db.get_meta("admin_password") is None


def _start_session():
    token, now = secrets.token_urlsafe(32), int(time.time())
    with db.connect() as con:
        con.execute("DELETE FROM admin_sessions WHERE expires_at < ?", (now,))
        con.execute("INSERT INTO admin_sessions VALUES (?,?)",
                    (auth._sha(token), now + SESSION_HOURS * 3600))
    return token


def set_password(password):
    """First visit only. Afterwards the password can only be changed with the old one."""
    if not needs_setup():
        raise UserError("The password is already set.", 409)
    if time.time() > int(db.get_meta("admin_setup_until") or 0):
        raise UserError("This setup link has expired. Run python -m src admin again.", 403)
    _store_password(password)
    return _start_session()


def _store_password(password):
    if not 12 <= len(password) <= 200:
        raise UserError("Use 12 to 200 characters for the admin password.")
    with db.connect() as con:
        db.set_meta(con, "admin_password", auth._hash(password))


def _check(password, ip):
    attempts.hit(f"admin:{ip}")
    all_attempts.hit("admin")
    stored = db.get_meta("admin_password")
    if not stored or not auth._verify(stored, password[:200]):
        raise UserError("That password is incorrect.", 401)
    attempts.clear(f"admin:{ip}")


def log_in(password, ip):
    _check(password, ip)
    return _start_session()


def change_password(current, password, ip):
    _check(current, ip)
    _store_password(password)
    with db.connect() as con:
        con.execute("DELETE FROM admin_sessions")
    return _start_session()


def log_out(token):
    with db.connect() as con:
        con.execute("DELETE FROM admin_sessions WHERE token_hash=?", (auth._sha(token or ""),))


def signed_in(token):
    return bool(token) and db.row(
        "SELECT 1 FROM admin_sessions WHERE token_hash=? AND expires_at>?",
        (auth._sha(token), int(time.time()))) is not None


# --------------------------------------------------------------------- counting

def count_visit(page, user):
    """Count a page view without saying whose, and mark a signed-in fan active today."""
    day = games.today()
    with db.connect() as con:
        if page in PAGES:
            con.execute("""INSERT INTO page_views VALUES (?,?,1)
                           ON CONFLICT (day, page) DO UPDATE SET views = views + 1""", (day, page))
        if user:
            con.execute("INSERT OR IGNORE INTO activity VALUES (?,?)", (day, user["id"]))


def record_error(request, exc):
    route = request.scope.get("route")
    errors.append({"at": int(time.time()), "where": getattr(route, "path", "unknown"),
                   "what": type(exc).__name__})


def _one(sql, *params):
    return next(iter(db.row(sql, params).values())) or 0


def dashboard():
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=n)).isoformat() for n in range(29, -1, -1)]

    def daily(sql):
        found = {r["day"]: r["n"] for r in db.rows(sql, (days[0],))}
        return [found.get(d, 0) for d in days]

    def active(n):
        return _one("SELECT COUNT(DISTINCT user_id) FROM activity WHERE day >= ?", days[-n])
    signups = daily("""SELECT date(created_at, 'unixepoch') AS day, COUNT(*) AS n
                       FROM users GROUP BY 1 HAVING day >= ?""")
    favorites = db.rows("""SELECT d.driver_id AS id, d.given_name AS first, d.family_name AS last,
        COUNT(DISTINCT f.user_id) AS followers,
        (SELECT COUNT(*) FROM users WHERE favorite_driver = d.driver_id) AS favorites,
        (SELECT constructor_id FROM results WHERE driver_id = d.driver_id
         ORDER BY season DESC, round DESC LIMIT 1) AS team_id
        FROM follows f JOIN drivers d USING (driver_id) GROUP BY d.driver_id
        ORDER BY favorites DESC, followers DESC, last""")
    fans = db.rows("""SELECT u.name, u.created_at AS joined, d.family_name AS favorite,
        (SELECT MAX(day) FROM activity WHERE user_id = u.id) AS last_active,
        (SELECT COUNT(*) FROM daily_entries WHERE user_id = u.id) AS strategy,
        (SELECT COUNT(*) FROM rewinds WHERE user_id = u.id) AS rewind,
        (SELECT COUNT(*) FROM picks WHERE user_id = u.id) AS picks
        FROM users u LEFT JOIN drivers d ON d.driver_id = u.favorite_driver
        ORDER BY u.created_at DESC LIMIT 100""")
    synced = db.get_meta("last_sync")
    problems = [f"{r['key'].split(':')[1]}: {p}" for r in db.rows(
        "SELECT * FROM meta WHERE key LIKE 'problems:%' ORDER BY key DESC")
        for p in json.loads(r["value"])]
    return {
        "days": days,
        "fans": {"total": _one("SELECT COUNT(*) FROM users"), "new_week": sum(signups[-7:]),
                 "active_today": active(1), "active_week": active(7), "active_month": active(30),
                 "with_favorite": _one("SELECT COUNT(favorite_driver) FROM users")},
        "signups": signups,
        "active": daily("SELECT day, COUNT(*) AS n FROM activity WHERE day >= ? GROUP BY day"),
        "views": daily("SELECT day, SUM(views) AS n FROM page_views WHERE day >= ? GROUP BY day"),
        "pages": db.rows("""SELECT page, SUM(views) AS views FROM page_views WHERE day >= ?
                            GROUP BY page ORDER BY views DESC""", (days[0],)),
        "favorites": favorites, "list": fans,
        "games": {
            "strategy": daily("SELECT day, COUNT(*) AS n FROM daily_entries WHERE day >= ? GROUP BY day"),
            "rewind": daily("SELECT day, COUNT(*) AS n FROM rewinds WHERE day >= ? GROUP BY day"),
            "strategy_total": _one("SELECT COUNT(*) FROM daily_entries"),
            "rewind_total": _one("SELECT COUNT(*) FROM rewinds"),
            "picks_total": _one("SELECT COUNT(*) FROM picks")},
        "boards": {"strategy": games.strategy_board()[:10], "rewind": games.rewind_board()[:10]},
        "learned": db.rows("""SELECT track, plan, gain, beats, proven, tried, learned_at FROM learned_plans
                              ORDER BY proven DESC, beats DESC"""),
        "model": predictions.health(),
        "system": {"up_since": int(STARTED), "last_sync": int(synced) if synced else None,
                   "problems": problems, "errors": list(errors)[::-1],
                   "database_mb": round(config.DB_PATH.stat().st_size / 1e6, 1),
                   "laps": openf1.progress()}}
