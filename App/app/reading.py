"""A paper that the client sent fills in the boxes of a form.

The CRM's reader reads the paper with two tools, and this file compares the two. A box is filled only when both read the same and the value has the form of such
a value. The portal's own AI gets nothing of it. Whatever else the CRM says about a paper is not even looked at, so no page can show it. Nothing that was read is
kept here: only the number of the paper, until the client sends the form."""
import re
from datetime import datetime

from app.connections import NoAnswer
from app.record import POR_6
from app.rules import rule

WAITS, READ, NOT_IN_TIME, OFF = "waits", "read", "not in time", "off"
BOXES = {"street": "House and street", "town": "Town", "postcode": "Postcode"}
FORM_OF = {"street": lambda words: len(words) <= 100 and re.fullmatch(r"[\w' ,./&()-]+", words) and re.search(r"\d", words),
           "town": lambda words: len(words) <= 40 and len(words.split()) <= 4 and re.fullmatch(r"[^\W\d_][^\d_\W]*(?:[ '-]+[^\W\d_]+)*", words),
           "postcode": lambda words: re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}", words)}
NEEDED = 27  # of the 30 boxes of the practice set. No box may hold a wrong value


def reached(count):
    return count["right"] >= NEEDED and count["wrong"] == 0


def parts(whole):
    """An address in one line becomes the three boxes. What has not the form of its box becomes None."""
    lines = [" ".join(one.split()) for one in re.split(r"[,\n]", whole)] if isinstance(whole, str) else []
    lines = [one for one in lines if one]
    code = re.sub(r"\s", "", lines.pop()).upper() if lines else ""
    found = {"postcode": f"{code[:-3]} {code[-3:]}", "town": lines.pop() if lines else "", "street": ", ".join(lines)}
    if not FORM_OF["postcode"](found["postcode"]):
        return dict.fromkeys(BOXES)  # without a postcode at the end nobody knows which line is the town
    return {name: found[name] if FORM_OF[name](found[name]) else None for name in BOXES}


def boxes(both):
    """The value for each box on which the two readings agree. Capitals do not count. The words are those of the first reading."""
    first, second = (parts(one) for one in both)
    return {name: first[name] if first[name] and second[name] and first[name].casefold() == second[name].casefold() else "" for name in BOXES}


class Readings:
    """The newest paper of each client for the form "Change my address"."""
    def __init__(self, database, clock, reader, switches):
        self.database, self.clock, self.reader, self.switches = database, clock, reader, switches
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS readings (client TEXT PRIMARY KEY, paper TEXT, at TEXT, state TEXT)")

    def start(self, session, paper):
        with self.database.change() as db:
            db.execute("INSERT OR REPLACE INTO readings VALUES (?, ?, ?, ?)", [session.client, paper, self.clock().isoformat(), WAITS if self.switches.may(POR_6) else OFF])

    def paper(self, session):
        found = self.database.rows("SELECT * FROM readings WHERE client = ?", [session.client])
        return found[0] if found else None

    def look(self, session):
        """(state, boxes). After the time is over it stays over, so nothing changes under the client's hands."""
        one, empty = self.paper(session), dict.fromkeys(BOXES, "")
        if one["state"] in (NOT_IN_TIME, OFF):
            return one["state"], empty
        try:
            values = self.reader.values(one["paper"])
        except NoAnswer:
            values = None
        if values is not None:
            self._state(session, READ)
            return READ, boxes(values.get("address", (None, None)))
        if one["state"] == WAITS and (self.clock() - datetime.fromisoformat(one["at"])).total_seconds() < rule("paper_read_seconds", self.clock()):
            return WAITS, empty
        self._state(session, NOT_IN_TIME)
        return NOT_IN_TIME, empty

    def _state(self, session, state):
        with self.database.change() as db:
            db.execute("UPDATE readings SET state = ? WHERE client = ?", [state, session.client])

    def forget(self, session):
        with self.database.change() as db:
            db.execute("DELETE FROM readings WHERE client = ?", [session.client])
