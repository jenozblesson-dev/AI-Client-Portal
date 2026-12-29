"""Makes easy sign-ins for the made-up accounts of the test copy: the password of each member of staff is the sign-in name, and the password of each client is the
client number, such as FW1001. This is only for a test app on one laptop. Never do this in an app that real people use.
The app itself has not changed: its setup page still makes long random passwords, and its pages still want at least 12 characters from a client.

Start it in the project folder, after the portal has run once: python code-tests/easy_passwords.py
After "Start again from 4 January 2027" the sign-ins of the clients are gone, so start it once more.
A client still needs the code from the page "Practice phone". No notice goes out, and a closed access stays closed.
"""
import secrets
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from app import files, staff as website, staff_accounts as accounts  # noqa: E402
from app.clock import Clock  # noqa: E402
from app.database import Database  # noqa: E402
from app.model import settings  # noqa: E402
from app.signing import SignIn, fingerprint, make_tables  # noqa: E402

LONG_AGO = "2026-10-01T09:00:00"  # with a newer day core admin would ask for a call at every request, for 30 days


def make_easy(staff):
    if not staff.are_set_up():
        staff.set_up(accounts.staff_list(website.staff_file()))
    with closing(sqlite3.connect(staff.database)) as db, db:
        names = [row[0] for row in db.execute("SELECT name FROM accounts")]
        for name in names:
            salt = secrets.token_bytes(16)
            db.execute("UPDATE accounts SET salt = ?, password = ?, wrong = 0, locked_until = 0 WHERE name = ?", [salt, accounts._scramble(name, salt), name])
    return names


def clients_too(folder, now):
    """Every client who may register. Gives their numbers."""
    if settings().get("test_copy") is not True:
        sys.exit("Nothing has changed. This is no test copy, because \"test_copy\" in settings.json is not true.")
    allowed = [one["client"] for one in files.read(folder / "portal" / "door.json") or [] if one["may_register"] and not SignIn._is_new(one["phone_changed_on"], now)]
    database = Database(folder / "client-website" / "portal.sqlite")
    make_tables(database)
    with database.change() as db:
        for client in allowed:
            salt = secrets.token_bytes(16)
            db.execute("""INSERT INTO sign_in VALUES (?, ?, ?, ?, ?, NULL)
                ON CONFLICT (client) DO UPDATE SET salt = excluded.salt, password = excluded.password, registered_at = excluded.registered_at, password_at = excluded.password_at""", [client, salt, fingerprint(client, salt), LONG_AGO, LONG_AGO])
            db.execute("DELETE FROM tries WHERE number = ?", [client])
    return allowed


if __name__ == "__main__":
    ready = clients_too(PROJECT / "app-data", Clock(PROJECT / "app-data" / "clock.json").now())
    folder = PROJECT / "app-data" / "staff-website"
    folder.mkdir(parents=True, exist_ok=True)
    print(f"{len(make_easy(accounts.Accounts(folder / 'accounts.sqlite')))} accounts now have their sign-in name as the password.")
    print(f"{len(ready)} clients now have their client number as the password. They still need a code from the page \"Practice phone\"." if ready else "No client could get a sign-in yet. Start the portal once, wait a minute, and start this program again.")
