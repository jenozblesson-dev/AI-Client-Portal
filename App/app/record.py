"""The record for the control centre, in its common format 2: one line for each event, only added at the end, never changed.

No line holds a client number, a name or words of a client. A line about a fixed answer says only "Fixed text", so nobody can count the
questions about hidden matters. The control centre reads the file and never writes in it."""
import hashlib
import json
from datetime import datetime, timedelta

from app import days, files
from app.database import Database
from app.rules import rules_version
from app.saving import again

TOOL, FIRST = "portal", "0" * 64
POR_1, POR_2, POR_3, POR_4, POR_5, POR_6 = "POR-1", "POR-2", "POR-3", "POR-4", "POR-5", "POR-6"
CLOSING = 17  # the hour of the day line
FIXED_RULE, BOTH = "Fixed rule", "Both"


def fingerprint(line):
    """The code of one line, made from everything else in it."""
    return hashlib.sha256(json.dumps({name: value for name, value in line.items() if name != "code"}, sort_keys=True).encode()).hexdigest()


class Record:
    """The lines stand in the database and, for the control centre, in a file. The table "ended" remembers the last line, so lines that somebody deleted at the end leave a gap."""
    def __init__(self, folder):
        self.file, self.database = folder / "for-control-centre" / "ai-record.jsonl", Database(folder / "record" / "record.sqlite")
        with self.database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS lines (line INTEGER PRIMARY KEY, words TEXT, kind TEXT, at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS sentences (at TEXT, made INTEGER, not_shown INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS ended (only_one INTEGER PRIMARY KEY CHECK (only_one = 1), line INTEGER, code TEXT)")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:  # a new record, or one from before this table. Later a missing end stays missing, and the warning too
                self._remember(db, *self._last(db))
                db.execute("PRAGMA user_version = 1")

    def add(self, now, kind, job, **fields):
        """Gives the number of the line. Two programs write here, so the file is written while the database is locked."""
        with self.database.change() as db:
            return self._add(db, now, kind, job, fields)

    def _add(self, db, now, kind, job, fields):
        end = db.execute("SELECT line, code FROM ended").fetchone()
        number, before = (end["line"], end["code"]) if end else self._last(db)  # from where the record ended, also when somebody deleted the last lines, so the gap stays
        line = {"format": 2, "line": number + 1, "tool": TOOL, "time": f"{now:%Y-%m-%dT%H:%M:%S}", "kind": kind, "job": job} | fields
        line["before"] = before
        line["code"] = fingerprint(line)
        db.execute("INSERT INTO lines VALUES (?, ?, ?, ?)", [line["line"], json.dumps(line), kind, line["time"]])
        if end:
            self._remember(db, line["line"], line["code"])
        self.file.parent.mkdir(parents=True, exist_ok=True)
        there = self._last_in_the_file()
        with again(self.file, lambda: open(self.file, "a", encoding="utf-8", newline="\n")) as file:  # with it, any line that was saved when the laptop went off
            file.writelines(row["words"] + "\n" for row in db.execute("SELECT words FROM lines WHERE line > ? ORDER BY line", [there]).fetchall())
        return line["line"]

    @staticmethod
    def _last(db):
        last = db.execute("SELECT line, words FROM lines ORDER BY line DESC LIMIT 1").fetchone()
        return (last["line"], json.loads(last["words"])["code"]) if last else (0, FIRST)

    @staticmethod
    def _remember(db, number, code):
        db.execute("INSERT OR REPLACE INTO ended VALUES (1, ?, ?)", [number, code])

    def _last_in_the_file(self):
        lines = again(self.file, self.file.read_bytes).splitlines() if self.file.exists() else []
        try:
            return json.loads(lines[-1])["line"] if lines else 0
        except (ValueError, KeyError, TypeError):
            return len(lines)

    def first_changed(self):
        """The number of the first line that does not fit, or None. It is one more than the last line when lines at the end are gone, or when the note of the end is gone.

        In the file, lines that are missing at the end are no fault: the next new line brings them back out of the database.
        One thing cannot be found here: somebody deletes the last lines in the database and in the file, and also writes a new end that fits. The control centre can
        find it, because it has read the lines before."""
        with self.database.change() as db:
            rows = db.execute("SELECT line, words FROM lines ORDER BY line").fetchall()
            end = db.execute("SELECT line, code FROM ended").fetchone()
            in_the_file = again(self.file, lambda: self.file.read_text(encoding="utf-8", errors="replace")).splitlines() if self.file.exists() else []
        before = FIRST
        for number, row in enumerate(rows, 1):
            line = _read(row["words"])
            if row["line"] != number or line.get("line") != number or line.get("before") != before or line.get("code") != fingerprint(line) or number <= len(in_the_file) and in_the_file[number - 1] != row["words"]:
                return number
            before = line["code"]
        return None if end and (end["line"], end["code"]) == (len(rows), before) and len(in_the_file) <= len(rows) else len(rows) + 1

    def alone(self, now, job, item, did, came_from, checks, made_by, model, second_check):
        return self.add(now, "alone", job, item=item, did=did, **{"from": came_from}, checks=checks, made_by=made_by, model=model, rules=rules_version(), second_check="needed" if second_check else "not needed")

    def count_sentences(self, now, made, not_shown):
        with self.database.change() as db:
            db.execute("INSERT INTO sentences VALUES (?, ?, ?)", [f"{now:%Y-%m-%dT%H:%M:%S}", made, not_shown])

    def close_the_day(self, now, counts=dict, went_out=lambda: None):
        """At 17:00 on each working day one line with four counts, all made from the saved lines. A day on which the portal was closed gets none.
        "counts" gives what goes out once a week, with the last day line of the week."""
        end = now.replace(hour=CLOSING, minute=0, second=0, microsecond=0)
        if now < end or days.working_day(now.date()) is False:  # with an unknown list of bank holidays each weekday gets its line
            return
        with self.database.change() as db:
            last = db.execute("SELECT line, at FROM lines WHERE kind = 'day' ORDER BY line DESC LIMIT 1").fetchone()
            if last and datetime.fromisoformat(last["at"]) >= end:
                return
            counted = {row["kind"]: row["count"] for row in db.execute("SELECT kind, COUNT(*) AS count FROM lines WHERE line > ? GROUP BY kind", [last["line"] if last else 0]).fetchall()}
            made = db.execute("SELECT COALESCE(SUM(made), 0) AS made, COALESCE(SUM(not_shown), 0) AS not_shown FROM sentences").fetchone()
            next_day = now.date() + timedelta(1)
            while days.working_day(next_day) is False:
                next_day += timedelta(1)
            more = counts() if next_day.isocalendar()[:2] != now.date().isocalendar()[:2] else {}
            self._add(db, now, "day", "all", {"alone": counted.get("alone", 0), "suggestions": counted.get("suggestion", 0), "sentences": made["made"], "not_shown": made["not_shown"]} | more)
            db.execute("DELETE FROM sentences")
        if more:
            went_out()

    def empty(self):
        with self.database.change() as db:
            for table in ("lines", "sentences"):
                db.execute(f"DELETE FROM {table}")
            self._remember(db, 0, FIRST)
            files.delete(self.file)


def _read(words):
    try:
        line = json.loads(words)
        return line if isinstance(line, dict) else {}
    except (ValueError, TypeError):
        return {}
