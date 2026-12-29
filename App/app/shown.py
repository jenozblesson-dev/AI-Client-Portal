"""One mark: the last day on which the client website showed a page to anybody. The door for changes needs it. When a change is to be taken back on or after the first day
of a new value, it goes back only when nobody can have seen or used this value."""


class Shown:
    def __init__(self, database, clock):
        self.database, self.clock = database, clock
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS shown (day TEXT)")

    def now(self):
        """Before and after each page is made, so that there is never a page without the mark. It writes only once a day."""
        today = f"{self.clock():%Y-%m-%d}"
        if self._day() != today:
            with self.database.change() as db:
                db.execute("DELETE FROM shown")
                db.execute("INSERT INTO shown VALUES (?)", [today])

    def _day(self):
        return (self.database.rows("SELECT day FROM shown") or [{"day": None}])[0]["day"]

    def last_day(self):
        """The last day of a page or a notice, or None when the mark is missing. Then nobody can tell."""
        if not (page := self._day()):
            return None
        return max(page, (self.database.rows("SELECT MAX(at) AS at FROM notices")[0]["at"] or "")[:10])
