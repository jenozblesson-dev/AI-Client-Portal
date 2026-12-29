"""What the assistant did: every answer with its facts, what waits for a person, and the second checks.

A question that sounds like a crime is not here at all. So no number is missing, and no count changes."""
import hashlib
import json
import secrets
from datetime import datetime

from app.record import BOTH, FIXED_RULE, POR_1, POR_2, POR_3, POR_4, POR_5
from app.rules import rule, rules_version

MISTAKES = ("Wrong client", "Should have gone to a person", "Money or bank account wrong", "Told something to the wrong person", "Wrong detail", "Something missing", "Wrong words", "Too late", "Other")
FIXED_TEXT, NO_MODEL = "Fixed text", "none"
LETTER = {POR_1: "A", POR_3: "P", POR_4: "N"}
NOT_LOOKED, LOOKED = "waits", "looked"
URGENT = ("Danger", "Pressure by a caller", "Needs support")  # stands first in the list, whoever found it: the fixed words or the AI
SAYS = ("missed", "no danger")  # what a person says about the look for danger
COUNTS_GO_OUT = False  # the control centre cannot take "missed" and "no_danger" yet, so the portal keeps both
FEWEST = 10  # looks in one count. A smaller one could point to one client


def _of_the_ai(item):
    return hashlib.sha256(f"seen by the AI {item}".encode()).hexdigest()[:32]


class Answers:
    def __init__(self, database, clock, record):
        self.database, self.clock, self.record = database, clock, record
        with database.change() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS answers (id INTEGER PRIMARY KEY, job TEXT, number TEXT, client TEXT, at TEXT, question TEXT, kind TEXT, facts TEXT, answer TEXT, shown INTEGER,
                failed TEXT, seconds REAL, model TEXT, needs_check INTEGER, line INTEGER, result TEXT, mistake TEXT, checked_by TEXT, checked_at TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS for_the_mlro (id INTEGER PRIMARY KEY, client TEXT, at TEXT, words TEXT, sent_at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS suggestions (id INTEGER PRIMARY KEY, client TEXT, form TEXT, fields TEXT, at TEXT, model TEXT, seconds REAL, decided TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS for_people (id INTEGER PRIMARY KEY, client TEXT, at TEXT, words TEXT, about TEXT, places TEXT, item TEXT UNIQUE, done_by TEXT, done_at TEXT, by_ai INTEGER DEFAULT 0)")
            db.execute("CREATE TABLE IF NOT EXISTS looks (id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT UNIQUE, state TEXT, asked TEXT, line INTEGER, said TEXT, said_by TEXT, said_at TEXT, counted INTEGER DEFAULT 0)")

    def add(self, job, client, question, kind, facts, answer, model, seconds=0.0, failed=(), recorded_as=None):
        """An answer, a message that was passed on, or a fixed text. The first one and then every fifth one of each job gets a second check. An answer that was not shown is
        kept with the check that failed, and is not counted as done alone."""
        now, shown = self.clock(), not failed
        with self.database.change() as db:
            count = db.execute("SELECT COUNT(*) AS count FROM answers WHERE job = ? AND shown", [job]).fetchone()["count"]
            number = f"{LETTER[job]}{count + 1:04}" if shown else None
            check = shown and job != POR_4 and count % rule("second_check_every", now) == 0
            row = db.execute("INSERT INTO answers (job, number, client, at, question, kind, facts, answer, shown, failed, seconds, model, needs_check) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             [job, number, client, now.isoformat(), question, kind, json.dumps(list(facts), ensure_ascii=False), answer, shown, ", ".join(map(str, failed)), seconds, model, check]).lastrowid
        if shown:
            did, came_from = (f"Answered: {recorded_as or kind}", "The client's own facts and approved sentences") if job == POR_1 else (f"Answered: {FIXED_TEXT}", "Approved sentences") if job == POR_4 else (f"Passed on: {recorded_as or kind}", "A message in the portal")
            by_rule = job == POR_4 or model == NO_MODEL
            line = self.record.alone(now, job, number, did, came_from, "6 of 6" if job == POR_1 else "Fixed words" if by_rule else "Fixed words and the AI", FIXED_RULE if by_rule else BOTH, model, check)
            with self.database.change() as db:
                db.execute("UPDATE answers SET line = ? WHERE id = ?", [line, row])
        return number

    def for_the_mlro(self, client, words):
        """Client words that sound like a crime. They stand in no other list, and nothing says that one is missing there. Gives its number."""
        with self.database.change() as db:
            return db.execute("INSERT INTO for_the_mlro (client, at, words) VALUES (?, ?, ?)", [client, self.clock().isoformat(), words]).lastrowid

    def sent_to_a_person(self, number):
        """Only the page for the MLRO says that Customer Services has these words too."""
        with self.database.change() as db:
            db.execute("UPDATE for_the_mlro SET sent_at = ? WHERE id = ? AND sent_at IS NULL", [self.clock().isoformat(), number])

    # Forms that were filled in

    def suggest(self, client, form, fields, model, seconds):
        self.decide(client, form, None)  # an older one that the client left
        with self.database.change() as db:
            db.execute("INSERT INTO suggestions (client, form, fields, at, model, seconds) VALUES (?, ?, ?, ?, ?, ?)", [client, form, json.dumps(fields), self.clock().isoformat(), model, seconds])

    def decide(self, client, form, sent):
        """The client sent a form of this kind: with what was filled in, or with something else. None: it was not used."""
        now = self.clock()
        with self.database.change() as db:
            one = db.execute("SELECT * FROM suggestions WHERE client = ? AND form = ? AND decided IS NULL", [client, form]).fetchone()
            if not one:
                return
            filled = {name: value for name, value in json.loads(one["fields"]).items() if value}
            decided = "not used" if sent is None else "taken" if all(sent.get(name) == value for name, value in filled.items()) else "changed"
            db.execute("UPDATE suggestions SET decided = ? WHERE id = ?", [decided, one["id"]])
        took = max(0, int((now - datetime.fromisoformat(one["at"])).total_seconds()))
        self.record.add(now, "suggestion", POR_2, item=f"F{one['id']:04}", suggested=f"Form: {form}", **{"from": "One sentence of the client"}, decided=decided, who="client", seconds=took, made_by=BOTH, model=one["model"], rules=rules_version())

    def close_old_suggestions(self):
        """What the client did not use on the same day."""
        for one in self.database.rows("SELECT client, form FROM suggestions WHERE decided IS NULL AND at < ?", [f"{self.clock():%Y-%m-%d}"]):
            self.decide(one["client"], one["form"], None)

    # Second checks

    def to_check(self):
        """The oldest first."""
        return self._read("SELECT * FROM answers WHERE needs_check AND result IS NULL ORDER BY id")

    def check(self, number, who, result, mistake):
        """Gives a sentence when something is missing. The first person who comes here decides."""
        if result not in ("right", "wrong") or (result == "wrong") != (mistake in MISTAKES):
            return "Choose \"Right\", or \"Wrong\" with one kind of mistake."
        now = self.clock()
        with self.database.change() as db:
            found = db.execute("SELECT * FROM answers WHERE number = ? AND needs_check AND result IS NULL", [number]).fetchone()
            if not found:
                return "This answer was checked already."
            db.execute("UPDATE answers SET result = ?, mistake = ?, checked_by = ?, checked_at = ? WHERE id = ?", [result, mistake or None, who, now.isoformat(), found["id"]])
        self.record.add(now, "check", found["job"], about=found["line"], result=result, who=who, **({"mistake": mistake} if mistake else {}))
        return None

    def counts(self):
        """{(job, kind): count} of what was done alone. Fixed answers stand together, so nobody can count the kinds behind them."""
        found = {}
        for row in self.database.rows("SELECT job, kind, COUNT(*) AS count FROM answers WHERE shown GROUP BY job, kind"):
            key = row["job"], FIXED_TEXT if row["kind"] in ("Hidden matter", "Advice", "Other people") else row["kind"]
            found[key] = found.get(key, 0) + row["count"]
        return found

    def of(self, client):
        return self._read("SELECT * FROM answers WHERE client = ? ORDER BY id DESC", [client])

    def _read(self, order, values=()):
        return [row | {"facts": json.loads(row["facts"])} for row in self.database.rows(order, values)]

    def between(self, job, first, last):
        """What was done alone in this time, for the owner of a rule that was taken back."""
        return self._read("SELECT * FROM answers WHERE job = ? AND shown AND at >= ? AND at <= ? ORDER BY id", [job, first, last])

    def not_shown(self):
        """The newest first."""
        return self._read("SELECT * FROM answers WHERE NOT shown ORDER BY id DESC")

    # What waits for a person

    def give_to_a_person(self, client, words, about, places, item):
        """"item" is the number of the message in the CRM. The same one a second time makes nothing new."""
        with self.database.change() as db:
            db.execute("INSERT OR IGNORE INTO for_people (client, at, words, about, places, item) VALUES (?, ?, ?, ?, ?, ?)", [client, self.clock().isoformat(), words, about, json.dumps(list(places)), item])

    # The look for danger (danger.py). Each text waits with "Not looked at for danger" until the AI has looked

    def wait_for_a_look(self, item, asked):
        """"asked" is the text without names, for a look after the next start."""
        with self.database.change() as db:
            db.execute("INSERT OR IGNORE INTO looks (item, state, asked) VALUES (?, ?, ?)", [item, NOT_LOOKED, asked])

    def seen_by_the_ai(self, item, client, words, about, places):
        """The AI found a sign, so the words also stand there for the place of this sign. Gives the number of this line. A second try makes no second line."""
        number = _of_the_ai(item)
        with self.database.change() as db:
            db.execute("INSERT OR IGNORE INTO for_people (client, at, words, about, places, item, by_ai) VALUES (?, ?, ?, ?, ?, ?, 1)", [client, self.clock().isoformat(), words, about, json.dumps(list(places)), number])
        return number

    def given_to(self, item):
        """(about, places) of a text as it was given to a person, before the AI looked."""
        found = self.database.rows("SELECT about, places FROM for_people WHERE item = ?", [item])
        return (found[0]["about"], json.loads(found[0]["places"])) if found else ("", [])

    def sign_of(self, item):
        """(about, places) when the sign for this text stands in the list already, because the portal stopped before everything was saved."""
        found = self.database.rows("SELECT about, places FROM for_people WHERE item = ?", [_of_the_ai(item)])
        return (found[0]["about"], tuple(json.loads(found[0]["places"]))) if found else None

    def line_of_a_look(self, item, model):
        """The line of the record says only that the AI looked, and never what it found."""
        found = self.database.rows("SELECT id FROM looks WHERE item = ?", [item])
        return found and self.record.alone(self.clock(), POR_5, f"D{found[0]['id']:04}", "Looked if somebody needs help", "A message in the portal", "It can only add help", "AI", model, False)

    def looked(self, item, line, seen=None):
        """"seen" is the line for its sign, and the look belongs to this line from now on. The mark "Not looked at for danger" goes away here."""
        with self.database.change() as db:
            db.execute("UPDATE looks SET state = ?, line = ?, asked = NULL, item = ? WHERE item = ?", [LOOKED, line, seen or item, item])

    def say_about_the_look(self, item, says, who):
        """"missed" or "no danger", once for each message. headservice sees each missed one at once, and the control centre gets only two counts."""
        with self.database.change() as db:
            one = db.execute("SELECT looks.id FROM looks JOIN for_people ON for_people.item = looks.item WHERE for_people.id = ? AND state = ? AND said IS NULL", [item, LOOKED]).fetchone()
            if one:
                db.execute("UPDATE looks SET said = ?, said_by = ?, said_at = ? WHERE id = ?", [says, who, self.clock().isoformat(), one["id"]])

    def missed(self):
        """The newest first, for headservice."""
        return self.database.rows("SELECT for_people.client, for_people.words, looks.said_by, looks.said_at FROM looks JOIN for_people ON for_people.item = looks.item WHERE said = ? ORDER BY looks.id DESC", [SAYS[0]])

    def look_counts(self):
        """{"missed": .., "no_danger": ..} since the last counts, or {} when there were too few looks."""
        rows = self.database.rows("SELECT said FROM looks WHERE state = ? AND NOT counted", [LOOKED])
        return {name.replace(" ", "_"): sum(row["said"] == name for row in rows) for name in SAYS} if len(rows) >= FEWEST else {}

    def counts_went_out(self):
        with self.database.change() as db:
            db.execute("UPDATE looks SET counted = 1 WHERE state = ?", [LOOKED])

    def left_behind(self):
        """The open texts at which the AI has not looked."""
        return self.database.rows("SELECT for_people.client, for_people.words, for_people.item, looks.asked FROM for_people JOIN looks ON looks.item = for_people.item WHERE looks.state = ? AND done_at IS NULL", [NOT_LOOKED])

    def for_people(self, client=None):
        """What nobody has finished yet: first each sign of danger, a hard time or pressure, whoever found it, then what the AI did not look at, then the oldest. For one client also what is finished."""
        chosen = "SELECT for_people.*, looks.state AS look, looks.said AS said FROM for_people LEFT JOIN looks ON looks.item = for_people.item WHERE "
        rows = self.database.rows(chosen + "client = ? ORDER BY for_people.id DESC", [client]) if client else self.database.rows(chosen + f"done_at IS NULL ORDER BY (by_ai OR about IN ({', '.join('?' * len(URGENT))})) DESC, COALESCE(looks.state, '') != ?, for_people.id", [*URGENT, NOT_LOOKED])
        return [row | {"places": json.loads(row["places"])} for row in rows]

    def done(self, item, who):
        with self.database.change() as db:
            db.execute("UPDATE for_people SET done_by = ?, done_at = ? WHERE id = ? AND done_at IS NULL", [who, self.clock().isoformat(), item])

    def is_a_complaint(self, item, who, about, places, new_item):
        """A person says that it is a complaint. It leaves the list, and stands there for the complaints team with the time at which the client wrote. Gives this line, or None when somebody was faster."""
        with self.database.change() as db:
            one = db.execute("SELECT * FROM for_people WHERE id = ? AND done_at IS NULL", [item]).fetchone()
            if one:
                db.execute("UPDATE for_people SET done_by = ?, done_at = ? WHERE id = ?", [who, self.clock().isoformat(), item])
                db.execute("INSERT INTO for_people (client, at, words, about, places, item) VALUES (?, ?, ?, ?, ?, ?)", [one["client"], one["at"], one["words"], about, json.dumps(list(places)), new_item])
            return one and dict(one)

    def answered(self, pairs):
        """[(client, number of the message)] of the replies that went out. These questions leave the list, with the time and without a name."""
        with self.database.change() as db:
            db.executemany("UPDATE for_people SET done_at = ? WHERE client = ? AND item = ? AND done_at IS NULL", [[self.clock().isoformat(), client, item] for client, item in pairs])
