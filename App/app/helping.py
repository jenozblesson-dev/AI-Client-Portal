"""How Customer Services helps with a sign-in: unlock, start again, close the access and open it again. Each step needs a call back to the number that we hold,
only closing does not: somebody with a stolen phone would answer it. Closing needs a reason.
Nobody can see or choose a password here, and nobody can sign in for a client."""
from datetime import datetime, timedelta

from app import signing, updates
from app.rules import rule

STEPS = {"unlock": "Unlock", "start-again": "Start again", "close": "Close access", "open": "Open access again"}
DIED = "The client has died"
WHY_CLOSED = ("The client asked for it", "Somebody else may have the password or the phone", DIED)  # never a hidden matter: the client would see it


class Helping:
    def __init__(self, database, clock):
        self.database, self.clock = database, clock
        signing.make_tables(database)
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS staff_log (id INTEGER PRIMARY KEY, at TEXT, who TEXT, client TEXT, what TEXT)")

    def _row(self, order, client):
        return next(iter(self.database.rows(order, [client])), {})

    def state(self, client):
        now = self.clock()
        own, tries, access = (self._row(f"SELECT * FROM {table} WHERE {key} = ?", client) for table, key in (("sign_in", "client"), ("tries", "number"), ("access", "client")))
        until = tries.get("pause_until") and datetime.fromisoformat(tries["pause_until"])
        first = f"{(now - timedelta(days=rule('phone_changed_days', now))).date()}"
        return {"registered_at": own.get("registered_at") if own.get("password") else None, "last_at": own.get("last_at"), "wrong": tries.get("wrong", 0),
                "pause_until": until if until and now < until <= now + timedelta(minutes=rule("lock_minutes", now)) else None, "closed_by": access.get("closed_by"), "closed_at": access.get("closed_at"), "closed_why": access.get("closed_why"),
                "call_first": bool(self.database.rows("SELECT 1 FROM call_first WHERE client = ? AND day >= ?", [client, first]))}

    def possible(self, client):
        """The steps that fit now. After a death the access is not opened again."""
        one = self.state(client)
        return ("unlock", "start-again", "close") if not one["closed_at"] else () if one["closed_why"] == DIED else ("open",)

    def step(self, step, client, who, why=""):
        with self.database.change() as db:
            if step == "unlock":
                db.execute("DELETE FROM tries WHERE number = ?", [client])
            else:
                db.execute("INSERT INTO access (client, turn) VALUES (?, 1) ON CONFLICT (client) DO UPDATE SET turn = turn + 1", [client])  # everybody who is signed in with this number is signed out
            if step in ("start-again", "open"):  # the client registers again, because somebody else may know the password
                db.execute("DELETE FROM tries WHERE number = ?", [client])
                db.execute("UPDATE sign_in SET password = NULL WHERE client = ?", [client])
            if step in ("close", "open"):
                db.execute("UPDATE access SET closed_by = ?, closed_at = ?, closed_why = ? WHERE client = ?", [who, self.clock().isoformat(), why, client] if step == "close" else [None, None, None, client])
                updates.add(db, client, self.clock(), updates.CLOSED if step == "close" else updates.OPENED)  # never the reason
        self.log(who, client, f"{STEPS[step]}: {why}" if step == "close" else f"{STEPS[step]}, after a call back")

    def log(self, who, client, what):
        with self.database.change() as db:
            db.execute("INSERT INTO staff_log (at, who, client, what) VALUES (?, ?, ?, ?)", [self.clock().isoformat(), who, client, what])

    def logged(self, client):
        return self.database.rows("SELECT * FROM staff_log WHERE client = ? ORDER BY id DESC", [client])
