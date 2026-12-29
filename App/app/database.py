"""The portal's own file. Everything inside one change is saved together, or nothing is."""
import sqlite3
from contextlib import closing, contextmanager


class Database:
    def __init__(self, file):
        self.file = file
        file.parent.mkdir(parents=True, exist_ok=True)

    def _open(self):
        db = sqlite3.connect(self.file, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def change(self):
        """Only one change at a time. A second one waits until the first is finished."""
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def empty(self):
        with self.change() as db:
            for table in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
                db.execute(f'DELETE FROM "{table["name"]}"')

    def rows(self, order, values=()):
        with closing(self._open()) as db:
            return [dict(row) for row in db.execute(order, values)]
