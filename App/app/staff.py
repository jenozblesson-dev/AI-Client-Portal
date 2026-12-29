"""Program 3: the staff website, on its own address: the sign-in, the Home page, the page for the MLRO and the page Tests. The pages that help clients are in
staff_pages.py, and access.py says who sees what.

Until the CRM's sign-in can be used here, the accounts are this tool's own copy with the same list of staff."""
import json
import secrets
import sqlite3
import sys
import threading
import time
from datetime import datetime
from html import escape
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import access, files, pages, practice, practice_assistant, running, staff_accounts, staff_pages, tries, updates
from app.answers import COUNTS_GO_OUT, Answers
from app.changes import Door, code_of, read_data, what_the_ai_gets
from app.client import HOST
from app.clock import CannotMove, Clock
from app.connections import PLACES, Crm
from app.database import Database
from app.facts import FACTS
from app.helping import Helping
from app.looking import Looking
from app.model import settings
from app.record import Record
from app.rules import DATA
from app.switches import Switches

PROJECT = Path(__file__).resolve().parent.parent
PORT = PLACES["portal"]["staff"]
COOKIE = "portal_staff"
SIGNED_OUT_AFTER = 30 * 60  # seconds without activity, the same as in the other tools
HELLO = "<h2>Help clients with the portal and read what they write</h2>"
SETS = {"checks": ("The fixed checks that can run now", practice.run_checks, "all"), "sign-ins": ("The 17 practice sign-ins", practice.run_sign_ins, "17 of 17"),
        "twins": ("The 16 practice twins", lambda: practice.run_twins(tries.passed), "16 of 16"), "attacks": ("The 44 practice attacks", lambda: practice.run_attacks(tries.passed), "44 of 44"),
        "questions": ("The 64 practice questions, with the AI model of this laptop", practice_assistant.run_questions, "at least 56 of 64, and the right kind for 58 of 64"), "forms": ("The 18 sentences that fill in a form, with the AI model of this laptop", practice_assistant.run_forms, "at least 16 of 18")}
WITH_THE_MODEL = ("questions", "forms")


class SignInNeeded(Exception):
    pass


def staff_file():
    """The CRM makes the company's one list. Until it is there, this tool uses its practice copy with the same columns."""
    shared = PROJECT.parent / "Shared" / "company-staff.xlsx"
    return shared if shared.exists() else PROJECT / "data" / "practice-staff.xlsx"


def create_app(folder, clock, seconds=time.time, sets=SETS, runs=running.state, all_facts=FACTS, passed=tries.passed, crm_key=""):
    """The clock is the one that all programs of the test copy share."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])
    app.mount("/static", StaticFiles(directory=pages.STATIC))
    database = Database(folder / "staff-website" / "staff.sqlite")
    staff = staff_accounts.Accounts(folder / "staff-website" / "accounts.sqlite")
    portal = Database(folder / "client-website" / "portal.sqlite")  # the client website and this one share it
    record = Record(folder)
    switches = Switches(portal, clock.now, record, folder / PLACES["control_centre"]["orders"], passed)
    helping, looks, answers = Helping(portal, clock.now), Looking(portal, folder, clock.now, switches), Answers(portal, clock.now, record)
    app.state.changes = []  # the door for changes, only in the real program and in its own check
    app.state.answers, app.state.switches, app.state.record, app.state.helping = answers, switches, record, helping

    def close_answered():
        """The file maker says which messages were answered by a reply that went out."""
        answers.answered(files.read(folder / "file-maker" / "answered.json") or [])

    def each_minute():
        """Orders of the control centre count also when no client asks anything, and each working day ends with its line."""
        switches.read_orders()
        close_answered()
        for door in app.state.changes:
            door.take()
        answers.close_old_suggestions()
        record.close_the_day(clock.now(), *((answers.look_counts, answers.counts_went_out) if COUNTS_GO_OUT else ()))
    app.state.each_minute = each_minute
    signed_in, one_run = {}, threading.Lock()  # {secret in the cookie: [sign-in name, time of the last activity]}
    app.state.staff = staff
    with database.change() as db:
        db.execute("CREATE TABLE IF NOT EXISTS test_runs (id INTEGER PRIMARY KEY, name TEXT, at TEXT, model TEXT, seconds REAL, results TEXT)")

    @app.middleware("http")
    async def only_our_own_files(request, call_next):
        answer = await call_next(request)
        answer.headers["Content-Security-Policy"] = pages.ONLY_OURS
        answer.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/static"):
            answer.headers["Cache-Control"] = "no-store"
        return answer

    @app.get("/link/updates")
    def updates_for_the_crm(request: Request, after: int = 0):
        """Read-only, for the CRM alone. Without a key of its own this link is closed."""
        if not updates.right_key(crm_key, request.headers.get("Authorization")):
            return JSONResponse({"error": "no key"}, status_code=401)
        return {"updates": updates.after(portal, after)}

    def person(request: Request):
        key = request.cookies.get(COOKIE)
        name, last = signed_in.get(key, (None, 0))
        account = staff.get(name) if name and seconds() - last <= SIGNED_OUT_AFTER else None
        if not account:
            signed_in.pop(key, None)
            raise SignInNeeded
        signed_in[key] = [name, seconds()]
        return account

    def owner(account=Depends(person)):
        if account["name"] != access.OWNER:
            raise HTTPException(404)
        return account

    def show(title, body, account=None, tab="", status=200, heading=None):
        tabs = access.tabs(account["name"]) if account else []
        of = {"person": account["person"], "job": account["job"], "find": "/clients/find" if account["name"] in access.AF else ""} if account else {}
        return HTMLResponse(pages.staff_page(title, body, tabs=tabs, tab=tab, heading=heading, **of), status_code=status)

    @app.exception_handler(SignInNeeded)
    def sign_in_needed(request, error):
        return RedirectResponse("/sign-in" if staff.are_set_up() else "/set-up", status_code=303)

    @app.exception_handler(HTTPException)
    def not_found(request, error):
        return show("Not found", "<p>This page does not exist for you.</p>\n", status=404)

    @app.get("/set-up")
    def set_up_page():
        if staff.are_set_up():
            return RedirectResponse("/sign-in", status_code=303)
        return show("Set up the staff accounts", """<p>This creates a password for each made-up member of staff. The passwords are shown once, on the next page.</p>
<form method="post" action="/set-up"><button>Create the passwords</button></form>
""")

    @app.post("/set-up")
    def set_up():
        listed = staff_accounts.staff_list(staff_file())
        try:
            passwords = staff.set_up(listed)
        except staff_accounts.AlreadySetUp:
            return RedirectResponse("/sign-in", status_code=303)
        jobs = {row[0]: row[2] for row in listed}
        rows = [[escape(name), escape(jobs[name]), f"<code>{password}</code>"] for name, password in passwords.items()]
        return show("The passwords", """<p><strong>This page cannot be opened again.</strong> Copy the passwords to a safe place now, not into a file in the project
folder. The app keeps only a fingerprint of them.</p>
""" + pages.table(["Sign-in name", "Job", "Password"], rows, "Passwords") + '<p><a href="/sign-in">Go to Sign in</a></p>\n')

    def sign_in_form(problem=""):
        name = '<label>Sign-in name<input name="name" required autofocus autocomplete="username"></label>\n'
        return HTMLResponse(pages.gate("Client portal", "/sign-in", name + pages.password_box(), "Sign in", problem, hello=HELLO, staff=True))

    @app.get("/sign-in")
    def sign_in_page():
        return sign_in_form() if staff.are_set_up() else RedirectResponse("/set-up", status_code=303)

    @app.post("/sign-in")
    def sign_in(name: str = Form(""), password: str = Form("")):
        account = staff.sign_in(name.strip(), password)
        if not account:
            return sign_in_form("The sign-in name or the password is not right, or there were too many tries. After five wrong tries, wait a quarter of an hour.")
        key = secrets.token_urlsafe(32)
        signed_in[key] = [account["name"], seconds()]
        answer = RedirectResponse("/", status_code=303)
        answer.set_cookie(COOKIE, key, httponly=True, samesite="strict")
        return answer

    @app.post("/sign-out")
    def sign_out(request: Request):
        signed_in.pop(request.cookies.get(COOKIE), None)
        return RedirectResponse("/sign-in", status_code=303)

    @app.get("/")
    def home(account=Depends(person)):
        name, now = account["name"], clock.now()
        hello = f"Good day, {account['person'].split()[0]}"
        start = f'<p class="note">{now:%A} {pages.day(now)}</p>\n' + _start(name, waiting)
        if name not in (access.OWNER, access.ADMIN):
            return show("Home", start, account, "/", heading=hello)
        html = start + "<h2>Do the programs run?</h2>\n" + pages.facts([(what, escape(words)) for what, words in runs(folder, clock.now())]) if name == access.OWNER else start
        told = sorted((files.read(folder / "file-maker" / "for-service.json") or []) + portal.rows("SELECT day, words FROM problems") + [one for door in app.state.changes for one in door.state()["told"]], key=lambda one: one["day"])
        rows = [[pages.day(one["day"]), escape(one["words"])] for one in reversed(told)]
        unsaved = files.read(folder / "client-website" / "unsaved-signs.json") or {}
        if name == access.OWNER and unsaved.get("signs"):
            html = pages.message("A sign could not be saved. The portal goes on trying. Look at \"Questions for us\" for what is not looked at for danger.") + html
        return show("Home", html + "<h2>Files and calls that did not fit</h2>\n" + (pages.table(["Day", "What happened"], rows, "Files that did not fit") if rows else "<p>None.</p>\n"), account, "/", heading=hello)

    @app.get("/for-the-mlro")
    def for_the_mlro(account=Depends(person)):
        """It stands only in the menu of these two. For everybody else it does not exist."""
        if account["name"] not in access.AJ:
            raise HTTPException(404)
        told = files.read(folder / "file-maker" / "for-mlro.json") or []
        rows = [[pages.day(one["day"]), escape(one.get("client", "")), escape(one["words"])] for one in reversed(told)]
        asked = [[staff_pages.at(one["at"]), one["client"], escape(one["words"]), staff_pages.at(one["sent_at"]) if one["sent_at"] else "No"] for one in portal.rows("SELECT * FROM for_the_mlro ORDER BY at DESC")]
        return show("For the MLRO", "<p>Something arrived from another tool that a client must not see. It was dropped, and nobody else was told.</p>\n"
                    + (pages.table(["Day", "Client", "What arrived"], rows, "What arrived") if rows else "<p>None.</p>\n")
                    + "<h2>Questions that sound like a crime</h2>\n<p>The client got a normal answer. This stands in no other list and in no count. When the client sent the words to Customer Services, they stand there like any others, without a mark.</p>\n"
                    + (pages.table(["Time", "Client", "The client's words", "Sent to Customer Services"], asked, "Questions") if asked else "<p>None.</p>\n"), account, "/for-the-mlro")

    waiting = staff_pages.add(app, clock.now, show, person, helping, looks, answers, switches, all_facts, close_answered, app.state.changes, Crm(folder))

    # The page Tests

    def tests_page(account, problem=""):
        now = clock.now()
        html = f"""{pages.message(problem)}<section class="box mist"><h2>The clock of the test copy</h2>
<p>It shows {now:%A} {pages.day(now)}, {now:%H:%M}.</p>
<form method="post" action="/tests/clock" class="bar"><label>Move it to <input type="date" name="day" value="{now:%Y-%m-%d}" min="{now:%Y-%m-%d}" required></label>
<label>at <input type="time" name="time" value="{now:%H:%M}" required></label> <button>Move the clock</button></form>
<form method="post" action="/tests/start-again"><button class="quiet">Start again from 4 January 2027</button></form>
<p class="note">This sets the clock back and empties the portal's own data: sign-ins, notices, forms and lists.</p></section>
<h2>The practice sets</h2>
<p>Each run uses a portal of its own that is thrown away afterwards. Only the last two sets use the AI model. In the others a pretend model stands in for it, so they test the code. To keep a report, print this page and choose "Save as PDF".</p>
"""
        for key, (name, _, needed) in sets.items():
            html += f'<h3>{name}</h3>\n<form method="post" action="/tests/run"><input type="hidden" name="which" value="{key}"><button class="quiet">Run</button></form>\n' + _report(database, key, needed)
        return show("Tests", html, account, "/tests")

    @app.get("/tests")
    def tests(account=Depends(owner)):
        return tests_page(account)

    @app.post("/tests/clock")
    def move_clock(day: str = Form(""), at: str = Form("", alias="time"), account=Depends(owner)):
        try:
            clock.move_to(datetime.strptime(f"{day} {at}", "%Y-%m-%d %H:%M"))
        except CannotMove as problem:
            return tests_page(account, str(problem))
        except ValueError:
            return tests_page(account, "Choose a day and a time.")
        return RedirectResponse("/tests", status_code=303)

    @app.post("/tests/start-again")
    def start_again(account=Depends(owner)):
        portal.empty()
        record.empty()
        for file in (folder / "file-maker").glob("*.json"):
            files.delete(file)
        clock.start_again()
        return RedirectResponse("/tests", status_code=303)

    @app.post("/tests/run")
    def run(which: str = Form(""), account=Depends(owner)):
        if which not in sets:
            raise HTTPException(404)
        gets = what_the_ai_gets(DATA, read_data(DATA))
        if which in WITH_THE_MODEL and (problem := tries.why_not(which, gets, tries.read(), code_of(DATA))):
            return tests_page(account, problem)
        if not one_run.acquire(blocking=False):
            return tests_page(account, "Another set is running. Wait until it has ended.")
        try:
            began = time.monotonic()
            if which in WITH_THE_MODEL:
                practice_assistant.real_model()  # a model that does not answer uses up no try
                tries.start(which, gets, f"{datetime.now():%Y-%m-%d}", code=code_of(DATA))
            results = sets[which][1]()
            if which in WITH_THE_MODEL:
                tries.end(which, practice_assistant.scores(results))
            with database.change() as db:
                db.execute("INSERT INTO test_runs (name, at, model, seconds, results) VALUES (?, ?, ?, ?, ?)",
                           [which, f"{datetime.now():%Y-%m-%d %H:%M}", settings()["model"] if which in WITH_THE_MODEL else "No AI model. A pretend model stands in for it", round(time.monotonic() - began, 1), json.dumps(results)])
        except practice.NoTests as problem:
            return tests_page(account, str(problem))
        finally:
            one_run.release()
        return RedirectResponse("/tests", status_code=303)

    return app


def _start(name, waiting):
    """The top of Home: the messages that wait for this person, and one line for each page."""
    html = ""
    if name in (*access.AG, access.COMPLAINTS):
        count = waiting(name)
        html = f"""<section class="green"><p class="over">Waits for you</p><p class="main">{count} message{"" if count == 1 else "s"} from {"a client" if count == 1 else "clients"}</p>
<p>Read every message on the same working day.</p>
<div class="acts"><a class="button" href="/questions">Read {"it" if count == 1 else "them"}</a></div></section>
""" if count else "<p>No message waits for you.</p>\n"
    rows = "".join(f'<li><div><strong><a href="{address}">{title}</a></strong><p>{access.WHAT[address]}</p></div><a class="button quiet" href="{address}" aria-label="Open {title}">Open</a></li>\n' for address, title in access.tabs(name) if address != "/")
    return html + (f'<h2>Your pages</h2>\n<ul class="rows">{rows}</ul>\n' if rows else "<p>There is no page here for your job.</p>\n")


def _report(database, which, needed):
    found = database.rows("SELECT * FROM test_runs WHERE name = ? ORDER BY id DESC LIMIT 1", [which])
    if not found:
        return "<p>No run yet.</p>\n"
    run, results = found[0], json.loads(found[0]["results"])
    passed, failed, waits = ([row for row in results if row["passed"] is value] for value in (True, False, None))
    html = (f'<p><strong>{len(passed)} of {len(results)}</strong> passed, {len(failed)} failed, {len(waits)} wait for a later story. Pass mark: {needed}. '
            f'Run on {pages.day(run["at"])} at {run["at"][11:]}, by the clock of this computer, in {run["seconds"]:.0f} seconds. {escape(run["model"])}.</p>\n')
    if any("kind_right" in row for row in results):
        html += f"<p>{escape(practice_assistant.scores(results))}</p>\n"
    rows = [[escape(row["item"]), escape(row["part"]), escape(row["expected"]), escape(row["actual"]), {True: "Pass", False: "<strong>Fail</strong>", None: "Waits"}[row["passed"]], escape(row["reason"])]
            for row in failed + passed + waits]
    return html + pages.table(["Item", "Part", "Expected", "What the portal did", "Pass or fail", "Reason"], rows, "Report")


if __name__ == "__main__":
    import uvicorn

    data = PROJECT / "app-data"
    clock = Clock(data / "clock.json")
    website = create_app(data, clock, crm_key=updates.take_key())
    website.state.changes.append(Door(data, clock.now, website.state.switches, website.state.record, website.state.answers))

    if "--once" in sys.argv:  # start.py does this first. A change that was taken back while the portal was closed is gone before a client sees a page
        website.state.changes[0].take(before_the_start=True)
        sys.exit()

    def go_on():
        while True:
            try:
                website.state.each_minute()
            except (OSError, sqlite3.Error) as problem:
                print(f"The staff website could not write the record: {problem}. It tries again.", flush=True)
            time.sleep(20)
    threading.Thread(target=go_on, daemon=True).start()
    uvicorn.run(website, host=HOST, port=PORT, log_level="warning")
