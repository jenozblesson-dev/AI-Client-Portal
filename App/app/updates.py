"""The updates for the CRM, through a read-only link on the staff website.

An update has five fields: its own number, the client number, the day, one of five fixed texts, and a reference that can be empty. It never holds
the words of a client, an amount, the time of a sign-in, a wrong try, a sign that the AI found, the reason why an access was closed, or anything
from the list of hidden matters. A message, new details, a paper and a wishes form make no update: they reach the CRM through its inbox.
"""
import hmac
import os

REGISTERED, ASKED_FOR_MONEY, CLOSED, OPENED, APPLIED = "Registered for the portal", "Asked for money on the portal", "Portal access closed", "Portal access opened again", "Applied on the portal"
TEXTS = (REGISTERED, ASKED_FOR_MONEY, CLOSED, OPENED, APPLIED)
KEY = "FERNHAVEN_PORTAL_KEY_CRM"  # the name in the environment. The key itself is never in a file


def take_key():
    """Reads the key once and removes it from the environment, so that no program that this one starts can get it."""
    return os.environ.pop(KEY, "")


def right_key(own, header):
    kind, _, key = (header or "").partition(" ")
    return bool(own) and kind == "Bearer" and hmac.compare_digest(own.encode(), key.encode())


def prepare(db):
    # AUTOINCREMENT: a number is never used again, so "everything after number 41" misses nothing
    db.execute("CREATE TABLE IF NOT EXISTS updates (number INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT, day TEXT, text TEXT, reference TEXT)")


def add(db, client, now, text, reference=""):
    """In the same change of the database as what happened, so that neither exists without the other."""
    if text not in TEXTS:
        raise ValueError("An update has one of the fixed texts.")
    prepare(db)
    db.execute("INSERT INTO updates (client, day, text, reference) VALUES (?, ?, ?, ?)", [client, f"{now:%Y-%m-%d}", text, reference])


def after(database, number):
    with database.change() as db:
        prepare(db)
    return [{"number": row["number"], "client": row["client"], "day": row["day"], "update": row["text"], "reference": row["reference"]}
            for row in database.rows("SELECT * FROM updates WHERE number > ? ORDER BY number", [number])]
