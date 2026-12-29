"""New contact details, messages and papers. All of them go into the inboxes of the CRM, and a person works on them there. Nothing here
changes a client's data."""
import re
import secrets
from datetime import timedelta

from app.days import working_days
from app.rules import rule, text

FIELDS = {"address": "Address", "phone": "Phone number", "email": "Email address"}
MESSAGE, PAPER = "Message", "Paper"
LONGEST = 200  # letters in one detail
NOTICES = {"address": ("letter", "email"), "phone": ("text message", "email"), "email": ("email", "text message")}  # the first goes to the old detail, the second to one that does not change


def in_words(field):
    return FIELDS[field][0].lower() + FIELDS[field][1:]


def looks_right(field, value):
    if len(value) > LONGEST:
        return False
    if field == "email":
        return re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>.]{2,}", value) is not None
    if field == "phone":
        return re.fullmatch(r"\+?[\d\s()-]+", value) is not None and 10 <= len(re.sub(r"\D", "", value)) <= 15
    return len(value) >= 10 and len(value.split()) >= 3


def last_message(database, client):
    return next(iter(database.rows("SELECT * FROM messages WHERE client = ? ORDER BY id DESC LIMIT 1", [client])), None)


def told(database, client, drawer, now):
    """The text that belongs to the client's last message, until somebody answers it: the usual one, or for example the one about danger. The others name today, so they stay one day."""
    last, talk = last_message(database, client), drawer["messages"]
    fits = last and last["told"] and talk and talk[-1]["from"] == "client" and talk[-1]["words"] == last["words"]
    return last["told"] if fits and (last["told"] == "danger" or last["at"][:10] == f"{now:%Y-%m-%d}") else "message_received"


class Contact:
    def __init__(self, database, clock, signing, crm):
        self.database, self.clock, self.signing, self.crm = database, clock, signing, crm
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY, client TEXT, field TEXT, old TEXT, new TEXT, at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, client TEXT, words TEXT, at TEXT, item TEXT, about TEXT, told TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS opened (client TEXT PRIMARY KEY, day TEXT, count INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY, client TEXT, name TEXT, at TEXT)")

    # Details

    def _changes(self, session, days):
        first = (self.clock() - timedelta(days=days)).isoformat()
        return self.database.rows("SELECT * FROM changes WHERE client = ? AND at >= ? ORDER BY id", [session.client, first])

    def open_changes(self, session, drawer):
        """The fields for which a change waits. It is over when the CRM sends another value than the old one, or after two working days without an answer."""
        now = self.clock()
        waiting = [one for one in self._changes(session, rule("phone_changed_days", now)) if drawer["contact"][one["field"]] == one["old"]]
        gone = [working_days(one["at"][:10], f"{now:%Y-%m-%d}") for one in waiting]
        return {one["field"] for one, days in zip(waiting, gone) if days is None or days <= rule("days_address", now)}

    def ask_for_change(self, session, drawer, field, new, paper=None):
        """A prepared change for the CRM. A person calls the number that we hold today and confirms it. The notice goes to the old detail."""
        now, old = self.clock(), drawer["contact"][field]
        before = self._changes(session, rule("phone_changed_days", now))
        if any((one["field"], one["old"], one["new"], one["at"][:10]) == (field, old, new, f"{now:%Y-%m-%d}") for one in before):
            return  # two clicks. On another day it counts again, because perhaps nobody could reach the client
        with self.database.change() as db:
            db.execute("INSERT INTO changes (client, field, old, new, at) VALUES (?, ?, ?, ?, ?)", [session.client, field, old, new, now.isoformat()])
            for how, address in zip(NOTICES[field], (old, None)):
                self.signing.notice(db, "change_notice", session.client, now, how, address=address, what=in_words(field))
        self.crm.send("change", session.client, now, to="teamleader" if before else "service", field=field, old=old, new=new, **({"paper": paper} if paper else {}))

    # Messages

    def _new_messages(self, session, drawer):
        """Own messages that are not in the drawer yet. The drawer comes once a minute."""
        now = self.clock()
        since = (now - timedelta(minutes=rule("drawer_old_minutes", now))).isoformat()
        there = [(one["day"], one["words"]) for one in drawer["messages"] if one["from"] == "client"]
        new = []
        for one in self.database.rows("SELECT words, at FROM messages WHERE client = ? AND at >= ? ORDER BY id", [session.client, since]):
            key = (one["at"][:10], one["words"])
            if key in there:
                there.remove(key)
            else:
                new.append({"day": key[0], "from": "client", "words": key[1]})
        return new

    def with_new_ones(self, session, drawer):
        return drawer | {"messages": drawer["messages"] + self._new_messages(session, drawer)}

    @staticmethod
    def _last_day(drawer):
        """The newest day with a message from us, and how many came on it."""
        days = [one["day"] for one in drawer["messages"] if one["from"] == "us"]
        return (max(days), days.count(max(days))) if days else ("", 0)

    def unread(self, session, drawer):
        """How many messages from us came after the client's last words and after the last time the client opened the messages."""
        seen = next(iter(self.database.rows("SELECT day, count FROM opened WHERE client = ?", [session.client])), None) or {"day": "", "count": 0}
        since = 0
        for one in drawer["messages"]:
            since = since + 1 if one["from"] == "us" else 0
        days = [one["day"] for one in drawer["messages"] if one["from"] == "us"]
        new = sum(day > seen["day"] for day in days) + max(0, days.count(seen["day"]) - seen["count"])
        return min(since, new)

    def opened(self, session, drawer):
        if self.unread(session, drawer):
            with self.database.change() as db:
                db.execute("INSERT OR REPLACE INTO opened (client, day, count) VALUES (?, ?, ?)", [session.client, *self._last_day(drawer)])

    def message_problem(self, words):
        today = self.clock().date()
        if not words.strip():
            return text("message_empty", today)
        return text("message_long", today) if len(words) > rule("message_letters", today) else None

    def send_message(self, session, drawer, words, about, to, told=""):
        """The client's own words, as they are, with what they are about and for whom. "told" is the text that the client reads for it. Gives the number of the message and
        whether it is new. The same words again, with nothing after them, are two clicks. The drawer already has the new messages."""
        now, last = self.clock(), last_message(self.database, session.client)
        if last and last["about"] == about and drawer["messages"] and drawer["messages"][-1] == {"day": f"{now:%Y-%m-%d}", "from": "client", "words": words} and last["words"] == words:
            return last["item"], False
        item = secrets.token_hex(16)
        with self.database.change() as db:
            db.execute("INSERT INTO messages (client, words, at, item, about, told) VALUES (?, ?, ?, ?, ?, ?)", [session.client, words, now.isoformat(), item, about, told])
        self.crm.send("message", session.client, now, words=words, about=about, to=list(to), item=item)
        return item, True

    # Papers

    def send_paper(self, session, name, data, ending, type="Not sorted"):
        """Only our own code can name another type. The name of the file comes from the client and decides nothing. Gives the number of the paper."""
        now, name = self.clock(), re.sub(r"[^\w .()-]", "_", name.replace("\\", "/").split("/")[-1])[-100:]
        paper = self.crm.paper(session.client, now, name, data, ending, type)
        with self.database.change() as db:
            db.execute("INSERT INTO papers (client, name, at) VALUES (?, ?, ?)", [session.client, name, now.isoformat()])
        return paper

    def papers(self, session):
        """The papers that this client sent, the newest first: only the day and the name of the file."""
        return [{"day": one["at"][:10], "name": one["name"]} for one in self.database.rows("SELECT name, at FROM papers WHERE client = ? ORDER BY id DESC", [session.client])]
