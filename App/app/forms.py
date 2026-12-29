"""What a client typed in a form and did not send. It is kept for the next sign-in and never sent by itself."""
import json

LONGEST = 100  # letters in one field


class Forms:
    def __init__(self, database, clock):
        self.database, self.clock = database, clock
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS forms (client TEXT, kind TEXT, fields TEXT, at TEXT, by_assistant INTEGER, PRIMARY KEY (client, kind))")

    def keep(self, session, kind, fields, longest=LONGEST, by_assistant=False):
        with self.database.change() as db:
            db.execute("INSERT OR REPLACE INTO forms VALUES (?, ?, ?, ?, ?)", [session.client, kind, json.dumps({name: value[:longest] for name, value in fields.items()}), self.clock().isoformat(), by_assistant])

    def kept(self, session, kind):
        found = self.database.rows("SELECT fields FROM forms WHERE client = ? AND kind = ?", [session.client, kind])
        return json.loads(found[0]["fields"]) if found else None

    def note(self, session, kind):
        """The name of the text above a form that is not empty: the assistant filled it in, or the client left it."""
        found = self.database.rows("SELECT by_assistant FROM forms WHERE client = ? AND kind = ?", [session.client, kind])
        return "form_filled_page" if found and found[0]["by_assistant"] else "form_kept"

    def forget(self, session, kind):
        with self.database.change() as db:
            db.execute("DELETE FROM forms WHERE client = ? AND kind = ?", [session.client, kind])
