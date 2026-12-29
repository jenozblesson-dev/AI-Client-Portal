"""Signing in: registration, password, code, pause and session.

Three rules stand behind this code. A person who types something wrong never learns what was wrong. A client number that does not exist is
treated the same way and takes the same time. A password is kept only as a fingerprint, and a code only as a fingerprint and in memory."""
import hashlib
import hmac
import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app import door, updates
from app.rules import rule, text

REGISTER, SIGN_IN, CONFIRM, APPLY = "register", "sign in", "confirm", "apply"
EMAIL, LETTER = "email", "letter"
MOST_OPEN = 1000  # tries that wait for a code at the same time


class Wrong(Exception):
    """Something did not fit. Nobody is told what."""


class Pause(Exception):
    """There were too many wrong tries for this client number."""


class PasswordShort(Exception):
    pass


@dataclass(frozen=True)
class Session:
    """Who signed in. The client number of every page comes from here and from nowhere else."""
    client: str
    visit: str = ""  # a random number, so that the assistant remembers only the questions of this visit
    turn: int = 0  # Customer Services ends all sessions of a client by counting this up
    news: int = field(default=0, compare=False)  # messages from us that the client has not opened, for the menu


@dataclass(frozen=True)
class Waiting:
    """A person who did the first step and must now type a code."""
    what: str
    number: str  # as it was typed
    real: bool  # the first step was right, so a code went out
    fingerprint: bytes
    until: datetime


class Phones:
    """The practice phones. The codes are only in memory. Without a test copy nothing is kept, because no supplier for messages is chosen."""
    def __init__(self, practice):
        self.practice, self.messages = practice, deque(maxlen=50)

    def send(self, phone, words, at):
        if self.practice:
            self.messages.appendleft((phone, words, at))


def fingerprint(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)


def make_tables(database):
    """The staff website helps with sign-ins, so it needs the same tables, whichever program starts first."""
    with database.change() as db:
        db.execute("CREATE TABLE IF NOT EXISTS sign_in (client TEXT PRIMARY KEY, salt BLOB, password BLOB, registered_at TEXT, password_at TEXT, last_at TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS tries (number TEXT PRIMARY KEY, wrong INTEGER, pause_until TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS visits (client TEXT, at TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS call_first (client TEXT, day TEXT, PRIMARY KEY (client, day))")
        db.execute("CREATE TABLE IF NOT EXISTS notices (id INTEGER PRIMARY KEY, name TEXT, client TEXT, at TEXT, how TEXT, address TEXT, what TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS access (client TEXT PRIMARY KEY, turn INTEGER, closed_by TEXT, closed_at TEXT, closed_why TEXT)")


def visits(database, session, now):
    """The sign-ins that "My details" shows, the newest first."""
    first = now - timedelta(days=rule("signin_list_days", now))
    return [row["at"] for row in database.rows("SELECT at FROM visits WHERE client = ? AND at >= ? ORDER BY at DESC", [session.client, first.isoformat()])]


class SignIn:
    def __init__(self, database, folder, clock, phones):
        self.database, self.clock, self.phones = database, clock, phones
        self.find_in_door = door.finder(folder)
        self.key, self.lock = secrets.token_bytes(32), threading.Lock()
        self.waiting, self.sessions = {}, {}  # {secret in the browser's cookie: Waiting} and {secret: [Session, time of the last activity]}
        make_tables(database)

    # The first step

    def begin(self, what, number, secret):
        """Takes a client number with a date of birth, or with a password. Gives the secret for the cookie. It does not say if anything fitted."""
        now, number = self.clock(), number.strip().upper()[:20]
        if self._pause_until(number, now):
            raise Pause
        entry = self.find_in_door(number)
        real = self._may_register(entry, secret, now) if what == REGISTER else self._password_fits(number, secret)
        return self._send_code(what, number, real, entry, now)

    def _send_code(self, what, number, real, entry, now, message="code_message"):
        code, token = f"{secrets.randbelow(10 ** 6):06}", secrets.token_urlsafe(32)
        waiting = Waiting(what, number, real, self._code_fingerprint(token, code), now + timedelta(minutes=rule("code_minutes", now)))
        with self.lock:
            self.waiting = {key: one for key, one in self.waiting.items() if one.until > now}
            while len(self.waiting) >= MOST_OPEN:
                self.waiting.pop(next(iter(self.waiting)))
            self.waiting[token] = waiting
        words = text(message, now, code=code)
        if real and entry and entry["phone"]:
            self.phones.send(entry["phone"], words, now)
        return token

    def _may_register(self, entry, born, now):
        known = hmac.compare_digest(((entry or {}).get("date_of_birth") or "none").encode(), born.strip().encode())
        if not (entry and known and entry["may_register"] and entry["date_of_birth"]) or self._access(entry["client"])["closed_at"]:
            return False
        if self._is_new(entry["phone_changed_on"], now):
            with self.database.change() as db:
                db.execute("INSERT OR IGNORE INTO call_first VALUES (?, ?)", [entry["client"], f"{now:%Y-%m-%d}"])
            return False
        return True

    def _password_fits(self, number, password):
        found = self.database.rows("SELECT salt, password FROM sign_in WHERE client = ?", [number])
        typed = fingerprint(password, found[0]["salt"] if found else b"no such number..")
        password = found[0]["password"] if found else None  # it is empty after "Start again"
        return hmac.compare_digest(typed, password or bytes(len(typed))) and bool(password) and not self._access(number)["closed_at"]

    def _access(self, client):
        found = self.database.rows("SELECT turn, closed_at FROM access WHERE client = ?", [client])
        return found[0] if found else {"turn": 0, "closed_at": None}

    def _code_fingerprint(self, token, code):
        return hmac.new(self.key, f"{token} {code}".encode(), hashlib.sha256).digest()

    # The second step

    def finish_sign_in(self, token, code):
        """The password was typed before. The right code opens a session. Gives the secret for its cookie."""
        client, now = self._check_code(SIGN_IN, token, code), self.clock()
        with self.database.change() as db:
            db.execute("UPDATE sign_in SET last_at = ? WHERE client = ?", [now.isoformat(), client])
            db.execute("INSERT INTO visits VALUES (?, ?)", [client, now.isoformat()])
        secret = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[secret] = [Session(client, secrets.token_urlsafe(12), self._access(client)["turn"]), now]
        return secret

    def finish_registering(self, token, code, password):
        """A new password, for the first time or again. Everybody who is signed in with the old one is signed out."""
        now = self.clock()
        if len(password) < rule("password_letters", now):
            raise PasswordShort  # looked at before the code, so it says nothing about the client number
        client = self._check_code(REGISTER, token, code)
        salt = secrets.token_bytes(16)
        with self.database.change() as db:
            if not db.execute("SELECT 1 FROM sign_in WHERE client = ?", [client]).fetchone():  # a new password later is no news for the CRM
                updates.add(db, client, now, updates.REGISTERED)
            db.execute("""INSERT INTO sign_in VALUES (?, ?, ?, ?, ?, NULL)
                ON CONFLICT (client) DO UPDATE SET salt = excluded.salt, password = excluded.password, password_at = excluded.password_at""",
                       [client, salt, fingerprint(password, salt), now.isoformat(), now.isoformat()])
            for how in (EMAIL, LETTER):
                self.notice(db, "signin_notice", client, now, how)
        with self.lock:
            self.sessions = {key: one for key, one in self.sessions.items() if one[0].client != client}
            self.waiting = {key: one for key, one in self.waiting.items() if one.number != client}

    def _check_code(self, what, token, code):
        """Each first step has one code, and one try to type it. Gives the client number, or raises Wrong or Pause."""
        now = self.clock()
        with self.lock:
            waiting = self.waiting.pop(token, None)
        if not waiting or waiting.what != what:
            raise Wrong
        wrong = self._count(waiting.number, now)  # counted before looking, so that many tries at the same moment do not help
        fits = hmac.compare_digest(self._code_fingerprint(token, code.strip()), waiting.fingerprint)
        if fits and waiting.real and now < waiting.until:
            with self.database.change() as db:
                db.execute("DELETE FROM tries WHERE number = ?", [waiting.number])
            return waiting.number
        if wrong >= rule("wrong_tries", now):
            self._start_pause(waiting.number, now)
            raise Pause
        raise Wrong

    # A new code for a person who is signed in, before something is sent

    def new_code(self, session):
        now = self.clock()
        if self._pause_until(session.client, now):
            raise Pause
        return self._send_code(CONFIRM, session.client, True, self.find_in_door(session.client), now)

    def check_new_code(self, session, token, code):
        if self._check_code(CONFIRM, token, code) != session.client:
            raise Wrong

    # A code for a person who is no client yet

    def code_for(self, key, phone, message):
        """The key is a fingerprint and no client number. Without a phone nothing goes out, and the page says the same."""
        now = self.clock()
        if self._pause_until(key, now):
            raise Pause
        return self._send_code(APPLY, key, bool(phone), {"phone": phone} if phone else None, now, message)

    def check_code_for(self, key, token, code):
        if self._check_code(APPLY, token, code) != key:
            raise Wrong

    def counts_as_proof(self, session):
        """The sign-in does not prove who asks after a new phone number, a registration or a new password in the last days."""
        now, entry = self.clock(), self.find_in_door(session.client)
        own = self.database.rows("SELECT registered_at, password_at FROM sign_in WHERE client = ?", [session.client])
        return bool(entry and own) and not any(self._is_new(day, now) for day in (entry["phone_changed_on"], own[0]["registered_at"], own[0]["password_at"]))

    @staticmethod
    def _is_new(day, now):
        return bool(day) and (now.date() - date.fromisoformat(day[:10])).days <= rule("phone_changed_days", now)

    # Wrong tries

    def _pause_until(self, number, now, db=None):
        """The end of the pause, or None. The clock starts again with the portal, so a pause from a later time does not count."""
        order = "SELECT pause_until FROM tries WHERE number = ? AND pause_until IS NOT NULL"
        found = db.execute(order, [number]).fetchone() if db else next(iter(self.database.rows(order, [number])), None)
        until = found and datetime.fromisoformat(found["pause_until"])
        return until if until and now < until <= now + timedelta(minutes=rule("lock_minutes", now)) else None

    def _count(self, number, now):
        with self.database.change() as db:
            if self._pause_until(number, now, db):
                raise Pause
            db.execute("DELETE FROM tries WHERE number = ? AND pause_until IS NOT NULL", [number])  # an old pause is over
            db.execute("INSERT INTO tries VALUES (?, 1, NULL) ON CONFLICT (number) DO UPDATE SET wrong = wrong + 1", [number])
            wrong = db.execute("SELECT wrong FROM tries WHERE number = ?", [number]).fetchone()["wrong"]
        if wrong > rule("wrong_tries", now):
            raise Pause
        return wrong

    def _start_pause(self, number, now):
        with self.database.change() as db:
            db.execute("UPDATE tries SET pause_until = ? WHERE number = ?", [(now + timedelta(minutes=rule("lock_minutes", now))).isoformat(), number])
            if db.execute("SELECT 1 FROM sign_in WHERE client = ?", [number]).fetchone():
                self.notice(db, "pause_notice", number, now, EMAIL)

    @staticmethod
    def notice(db, name, client, now, how, address=None, what=None):
        """The name of the text, for whom, when and how. An address stands here only when the notice must go to an old one."""
        db.execute("INSERT INTO notices (name, client, at, how, address, what) VALUES (?, ?, ?, ?, ?, ?)", [name, client, now.isoformat(), how, address, what])

    def last_notices(self, most):
        """For the practice phone of the test copy."""
        return self.database.rows("SELECT * FROM notices ORDER BY id DESC LIMIT ?", [most])

    # The session

    def session(self, secret, active=True):
        """Who is behind this cookie, or None. A visit counts as activity, a question of the page about the time left does not."""
        now = self.clock()
        with self.lock:
            found = self.sessions.get(secret)
            if not found:
                return None
            if self._left(found, now) <= 0 or self._access(found[0].client)["turn"] != found[0].turn:
                del self.sessions[secret]
                return None
            if active:
                found[1] = now
            return found[0]

    def seconds_left(self, secret):
        with self.lock:
            found = self.sessions.get(secret)
            return max(0, self._left(found, self.clock())) if found else 0

    @staticmethod
    def _left(found, now):
        if found[1] > now + timedelta(minutes=1):
            return 0  # the clock of the test copy was set back
        return int((found[1] + timedelta(minutes=rule("signout_minutes", now)) - now).total_seconds())

    def sign_out(self, secret):
        with self.lock:
            self.sessions.pop(secret, None)

    def visits(self, session):
        return visits(self.database, session, self.clock())
