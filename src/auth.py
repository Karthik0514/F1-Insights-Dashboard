"""Accounts: argon2 passwords, server-side sessions, recovery codes."""

import hashlib
import re
import secrets
import sqlite3
import threading
import time
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error

from . import config, db

COOKIE = "f1_session"
_hasher = PasswordHasher()
_hashing = threading.BoundedSemaphore(4)  # each hash needs 64 MB of memory
_dummy_hash = _hasher.hash(secrets.token_hex(16))
_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"


class UserError(ValueError):
    """A problem the user can fix. The message is shown to them."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Throttle:
    """In-memory limit on attempts per key within a time window."""

    def __init__(self, limit, seconds):
        self.limit, self.seconds = limit, seconds
        self.seen, self.lock = {}, threading.Lock()

    def hit(self, *keys):
        now = time.monotonic()
        with self.lock:
            if len(self.seen) > 10000:
                self.seen = {k: v for k, v in self.seen.items() if v[-1] > now - self.seconds}
            for key in keys:
                recent = [t for t in self.seen.get(key, []) if t > now - self.seconds]
                if len(recent) >= self.limit:
                    raise UserError("Too many attempts. Wait 15 minutes and try again.", 429)
                self.seen[key] = recent + [now]

    def clear(self, key):
        with self.lock:
            self.seen.pop(key, None)


# Few attempts per visitor. The limit per account is much higher, so that a
# stranger cannot easily lock someone out by guessing wrong on purpose.
attempts = Throttle(10, 900)
account_attempts = Throttle(100, 900)
signups = Throttle(20, 900)


def _sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _hash(password):
    with _hashing:
        return _hasher.hash(password)


def _verify(password_hash, password):
    try:
        with _hashing:
            return _hasher.verify(password_hash, password)
    except Argon2Error:
        return False


def _check_password(password):
    if len(password) < 8:
        raise UserError("Use at least 8 characters for the password.")
    if len(password) > 200:
        raise UserError("Use at most 200 characters for the password.")


def _new_recovery_code():
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(5)) for _ in range(4))


def _normal_code(code):
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def _start_session(con, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    con.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    con.execute("INSERT INTO sessions VALUES (?,?,?)",
                (_sha(token), user_id, now + config.SESSION_DAYS * 86400))
    return token


RESERVED = ("admin", "moderator", "official", "support", "f1insights", "aistrategist", "aimodel",
            "ourmodel", "fanplaybook", "thefia", "formula1", "formulaone")


def _misleading(name):
    """Whether a display name could pass for the site itself, or imitates other letters."""
    scripts = {unicodedata.name(c, "?").split()[0] for c in name if c.isalpha()}
    if len(scripts & {"LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE"}) > 1:
        return True
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if c.isalnum())
    lookalike = plain.translate(str.maketrans("013457", "oieast"))
    return any(p.startswith(RESERVED) for p in (plain, lookalike)) or (
        re.split(r"\W+", name.casefold())[0] == "ai")


def sign_up(email, name, password, ip):
    email = email.strip().lower()
    name = " ".join(unicodedata.normalize("NFKC", name).split())
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise UserError("Enter a valid email address.")
    if not re.fullmatch(r"[\w .'-]{2,24}", name):
        raise UserError("Use 2 to 24 letters, numbers or spaces for the display name.")
    if _misleading(name):
        raise UserError("That display name could be mistaken for someone else. Choose another.")
    _check_password(password)
    signups.hit(f"signup:{ip}")
    code, password_hash = _new_recovery_code(), _hash(password)
    try:
        with db.connect() as con:
            user_id = con.execute(
                "INSERT INTO users (email, name, password_hash, recovery_hash, created_at) "
                "VALUES (?,?,?,?,?)",
                (email, name, password_hash, _sha(_normal_code(code)),
                 int(time.time()))).lastrowid
            return _start_session(con, user_id), code
    except sqlite3.IntegrityError as exc:
        if "email" in str(exc):
            raise UserError("That email already has an account. Log in instead.", 409) from None
        raise UserError("That display name is taken. Choose another.", 409) from None


def log_in(email, password, ip):
    email = email.strip().lower()
    attempts.hit(f"login:{ip}")
    account_attempts.hit(f"login:{email}")
    user = db.row("SELECT * FROM users WHERE email=?", (email,))
    # Always verify something, so timing does not reveal which emails exist.
    ok = _verify(user["password_hash"] if user else _dummy_hash, password[:200])
    if not (user and ok):
        raise UserError("Email or password is incorrect.", 401)
    attempts.clear(f"login:{ip}")
    account_attempts.clear(f"login:{email}")
    with db.connect() as con:
        return _start_session(con, user["id"])


def reset_password(email, code, password, ip):
    email = email.strip().lower()
    _check_password(password)
    attempts.hit(f"reset:{ip}")
    account_attempts.hit(f"reset:{email}")
    user = db.row("SELECT * FROM users WHERE email=?", (email,))
    if not user or not secrets.compare_digest(user["recovery_hash"], _sha(_normal_code(code))):
        raise UserError("That email and recovery code do not match.", 401)
    new_code, password_hash = _new_recovery_code(), _hash(password)
    with db.connect() as con:
        con.execute("UPDATE users SET password_hash=?, recovery_hash=? WHERE id=?",
                    (password_hash, _sha(_normal_code(new_code)), user["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        return _start_session(con, user["id"]), new_code


def change_password(user, current, password):
    attempts.hit(f"change:{user['id']}")
    if not _verify(user["password_hash"], current[:200]):
        raise UserError("The current password is incorrect.", 403)
    _check_password(password)
    password_hash = _hash(password)
    with db.connect() as con:
        con.execute("UPDATE users SET password_hash=? WHERE id=?",
                    (password_hash, user["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        return _start_session(con, user["id"])


def delete_account(user, password):
    attempts.hit(f"change:{user['id']}")
    if not _verify(user["password_hash"], password[:200]):
        raise UserError("The password is incorrect.", 403)
    with db.connect() as con:
        con.execute("DELETE FROM users WHERE id=?", (user["id"],))


def log_out(token):
    if token:
        with db.connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (_sha(token),))


def user_for(token):
    if not token:
        return None
    return db.row("""SELECT users.* FROM sessions JOIN users ON users.id = user_id
                     WHERE token_hash=? AND expires_at>?""", (_sha(token), int(time.time())))
