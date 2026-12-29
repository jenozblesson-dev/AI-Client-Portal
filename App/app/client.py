"""Program 2: the client website. It reads the drawers and never the inbox of the file maker. It answers only on this laptop."""
from contextlib import suppress
from dataclasses import replace
from datetime import timedelta
from html import escape
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import apply_pages, assistant_pages, client_pages, contact_pages, drawer, money_pages, more_pages, pages, tries
from app.answers import Answers
from app.applying import Applying
from app.assistant import Assistant
from app.danger import Looks
from app.clock import Clock
from app.connections import DOCUMENTS_KEY, PLACES, READER_KEY, CoreAdmin, Crm, Documents, Reader, take_key
from app.contact import Contact
from app.database import Database
from app.facts import FACTS, Finder
from app.forms import Forms
from app.model import Model
from app.passing import Passing
from app.reading import Readings
from app.record import Record
from app.rules import rule, shown, text
from app.shown import Shown
from app.signing import REGISTER, SIGN_IN, Pause, PasswordShort, Phones, SignIn, Wrong
from app.switches import Switches
from app.wishes import Wishes
from app.withdrawal import Withdrawals

PROJECT = Path(__file__).resolve().parent.parent
HOST, PORT = "127.0.0.1", PLACES["portal"]["clients"]  # 8000 to 8007 belong to the other tools
COOKIE, CODE_COOKIE = "portal_client", "portal_code"  # the apps share one address, so each has names of its own
TABS = [("/", "Home"), ("/accounts", "My money"), (contact_pages.ADDRESS, contact_pages.TITLE), ("/details", "My details")]


class SignInNeeded(Exception):
    pass


class NotFound(Exception):
    pass


def create_app(folder, clock, test_copy=True, core=None, model=None, all_facts=FACTS, passed=tries.passed, documents=None, reader=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])
    app.mount("/static", StaticFiles(directory=pages.STATIC))
    database = Database(folder / "client-website" / "portal.sqlite")
    phones, page_shown = Phones(practice=test_copy), Shown(database, clock)
    signing = SignIn(database, folder / "portal", clock, phones)
    open_drawer, forms = drawer.opener(folder / "portal", clock), Forms(database, clock)
    asked = Withdrawals(database, clock, signing, core or CoreAdmin(), Crm(folder))
    contact = Contact(database, clock, signing, Crm(folder))
    letters, record = Wishes(database, clock, contact), Record(folder)
    answers, switches = Answers(database, clock, record), Switches(database, clock, record, folder / PLACES["control_centre"]["orders"], passed)
    model = model or Model()
    passing = Passing(clock, contact, answers, switches, forms, asked, Looks(clock, model, switches), folder / "client-website" / "unsaved-signs.json")
    assistant = Assistant(clock, model, Finder(all_facts), answers, switches, forms, passing)
    app.state.assistant, app.state.answers, app.state.documents = assistant, answers, documents or Documents()
    app.state.signing, app.state.forms, app.state.asked, app.state.test_copy = signing, forms, asked, test_copy

    def html(title, body, status=200, session=None, tab="", heading=None, name=""):
        today = clock().date()
        banner = ""
        if session:
            minutes = rule("signout_warning_minutes", today)
            banner = (f'<div class="soon" role="alert" data-warn="{minutes * 60}" hidden><span>{escape(text("signout_soon", today))}</span>'
                      '<button type="button">Stay signed in</button></div>')
        page = pages.page(title, body, who=name or ("Signed in" if session else ""), tabs=TABS if session else (), tab=tab, banner=banner, script=True, heading=heading, news=session.news if session else 0)
        return HTMLResponse(page, status_code=status)

    @app.middleware("http")
    async def nothing_is_kept(request, call_next):
        page = not request.url.path.startswith("/static")  # our own programs look at such a file to see if the website runs
        if page:
            page_shown.now()
        answer = await call_next(request)
        answer.headers["Content-Security-Policy"] = pages.ONLY_OURS
        answer.headers["X-Content-Type-Options"] = "nosniff"
        answer.headers["Referrer-Policy"] = "no-referrer"
        if page:
            answer.headers["Cache-Control"] = "no-store"  # so that the next person at this computer sees nothing with "Back"
            page_shown.now()  # once more, because midnight may lie in between
        return answer

    # Who is there, and the own drawer

    def signed_in(request: Request):
        session = signing.session(request.cookies.get(COOKIE))
        if not session:
            raise SignInNeeded
        return session

    def own(request: Request, session=Depends(signed_in)):
        """The session and its drawer. No address, form or file name takes part in this."""
        request.state.session = session
        found = contact.with_new_ones(session, asked.with_new_ones(session, open_drawer(session)))
        return replace(session, news=contact.unread(session, found)), found

    @app.exception_handler(SignInNeeded)
    def sign_in_needed(request, error):
        return RedirectResponse("/sign-in", status_code=303)

    @app.exception_handler(drawer.NotNow)
    def not_now(request, error):
        return html("Not now", pages.said(text("not_now", clock().date())), 503, request.state.session)

    @app.exception_handler(NotFound)
    @app.exception_handler(HTTPException)
    def not_found(request, error):
        """One page for everything that is not there: a wrong address, and a number that belongs to somebody else."""
        session = signing.session(request.cookies.get(COOKIE))
        if not session:
            return RedirectResponse("/sign-in", status_code=303)
        return html("Not found", pages.said(text("page_not_found", clock().date())), 404, session)

    @app.exception_handler(Exception)
    def something_broke(request, error):
        return html("Not now", pages.said(text("not_now", clock().date())), 500)

    # Registering and signing in

    def below(links):
        """Under the green box: the other ways, and how to reach a person."""
        today = clock().date()
        return links + phone_link() + f'<p>{shown("client_phone", today)}, {shown("phone_hours", today)}</p>\n'

    def phone_link():
        return '<p><a href="/practice-phone" target="_blank">Open the practice phone</a> (test copy only)</p>\n' if test_copy else ""

    NUMBER = '<label>Client number<input name="number" required autofocus autocomplete="username" autocapitalize="characters" spellcheck="false"></label>\n'

    def sign_in_form(problem="", words=""):
        """The first page. The telephone number stands on the pages after it, and in the sentence after a wrong try."""
        hello = f"""<h2>See your money, ask for a payment, write to us</h2>
<p class="ways"><a href="/register">Set up your sign-in</a><a href="/apply">Become a client</a></p>
{phone_link()}"""
        return HTMLResponse(pages.gate("Client portal", "/sign-in", NUMBER + pages.password_box(), "Go on", problem, words, hello=hello, inside='<p class="new"><a href="/register?new=yes">Forgot password?</a></p>\n'))

    def register_form(problem="", heading="Set up your sign-in"):
        today = clock().date()
        born = f'<label>Date of birth<input name="born" type="date" required autocomplete="bday" max="{today}"></label>\n'
        return HTMLResponse(pages.gate(heading, "/register", NUMBER + born, "Go on", problem, pages.said(text("register_needs", today)), below('<p><a href="/sign-in">Go to Sign in</a></p>\n'), f"{heading} - Client portal"))

    def code_form(title, action, more="", problem=""):
        """The same page for everybody, whatever was typed before."""
        code = '<label>Code<input name="code" required autofocus inputmode="numeric" autocomplete="one-time-code"></label>\n'
        links = f'<p><a href="{action.removesuffix("/code")}">Start again</a></p>\n'
        return HTMLResponse(pages.gate(title, action, code + more, title, problem, pages.said(text("register_sent", clock().date())), below(links), f"{title} - Client portal"))

    def register_code_form(problem=""):
        return code_form("Save the password", "/register/code", pages.password_box("New password", "new-password", ' aria-describedby="least"')
                         + f'<p id="least">{escape(text("password_short", clock().date()))}</p>\n', problem)

    def go_to_code(address, token):
        answer = RedirectResponse(address, status_code=303)
        answer.set_cookie(CODE_COOKIE, token, httponly=True, samesite="strict")
        return answer

    @app.get("/sign-in")
    def sign_in_page():
        return sign_in_form()

    @app.post("/sign-in")
    def sign_in(number: str = Form(""), password: str = Form("")):
        try:
            return go_to_code("/sign-in/code", signing.begin(SIGN_IN, number, password))
        except Pause:
            return sign_in_form(text("signin_pause", clock().date()))

    @app.get("/sign-in/code")
    def sign_in_code_page():
        return code_form("Sign in", "/sign-in/code")

    @app.post("/sign-in/code")
    def sign_in_code(request: Request, code: str = Form("")):
        try:
            secret = signing.finish_sign_in(request.cookies.get(CODE_COOKIE), code)
        except (Pause, Wrong) as problem:
            return sign_in_form(text("signin_pause" if isinstance(problem, Pause) else "signin_wrong", clock().date()))
        signing.sign_out(request.cookies.get(COOKIE))  # the person before at this computer
        answer = RedirectResponse("/", status_code=303)
        answer.set_cookie(COOKIE, secret, httponly=True, samesite="strict")
        answer.delete_cookie(CODE_COOKIE)
        return answer

    @app.get("/register")
    def register_page(new: str = ""):
        """For the first time and after a forgotten password the steps are the same."""
        return register_form(heading="Choose a new password") if new else register_form()

    @app.post("/register")
    def register(number: str = Form(""), born: str = Form("")):
        try:
            return go_to_code("/register/code", signing.begin(REGISTER, number, born))
        except Pause:
            return register_form(text("signin_pause", clock().date()))

    @app.get("/register/code")
    def register_code_page():
        return register_code_form()

    @app.post("/register/code")
    def register_code(request: Request, code: str = Form(""), password: str = Form("")):
        try:
            signing.finish_registering(request.cookies.get(CODE_COOKIE), code, password)
        except PasswordShort:
            return register_code_form(text("password_short", clock().date()))
        except (Pause, Wrong) as problem:
            return register_form(text("signin_pause" if isinstance(problem, Pause) else "signin_wrong", clock().date()))
        return RedirectResponse("/registered", status_code=303)

    @app.get("/registered")
    def registered():
        return sign_in_form(words=pages.said(text("password_saved", clock().date())))

    @app.post("/sign-out")
    def sign_out(request: Request):
        signing.sign_out(request.cookies.get(COOKIE))
        answer = RedirectResponse("/signed-out", status_code=303)
        answer.delete_cookie(COOKIE)
        return answer

    @app.get("/signed-out")
    def signed_out(quiet: str = ""):
        return sign_in_form(words=pages.said(text("signed_out_quiet" if quiet else "signed_out", clock().date())))

    @app.get("/time-left")
    def time_left(request: Request):
        """The page asks how many seconds are left. This is not activity."""
        return JSONResponse({"seconds": signing.seconds_left(request.cookies.get(COOKIE))})

    @app.post("/stay")
    def stay(session=Depends(signed_in)):
        return Response(status_code=204)

    # The own pages

    @app.get("/")
    def home(mine=Depends(own)):
        session, found = mine
        return html("Home", client_pages.home(found, clock().date(), session.news, bool(letters.last(session))) + assistant_pages.box(clock().date(), switches), session=session, tab="/", heading=client_pages.greeting(found, clock()), name=found["for"])

    @app.get("/accounts")
    def accounts(mine=Depends(own)):
        session, found = mine
        return html("My money", client_pages.accounts(found, clock().date(), *money_pages.kept(forms, session, clock())), session=session, tab="/accounts", name=found["for"])

    @app.get("/accounts/{number}")
    def account(number: str, mine=Depends(own)):
        session, found = mine
        one = _in(found["accounts"], "account", number)
        return html(one["product"], client_pages.account(found, one, clock().date()), session=session, tab="/accounts", name=found["for"])

    @app.get("/requests")
    def requests(mine=Depends(own)):
        """An old address. The requests stand on "My money"."""
        return accounts(mine)

    @app.get("/requests/{number}")
    def request_page(number: str, mine=Depends(own)):
        session, found = mine
        one = _in(found["requests"], "number", number)
        return html(f"Request {one['number']}", client_pages.request(found, one, clock().date(), asked.asked_to_stop(session, number)), session=session, tab="/accounts", name=found["for"])

    async def typed_form(request: Request):
        return await request.form()

    money_pages.add(app, clock, html, own, signed_in, typed_form, _in, forms, asked, answers)
    reader = reader or Reader()
    app.state.applying = Applying(database, clock, signing, Crm(folder), reader, switches)
    apply_pages.add(app, clock, html, app.state.applying, more_pages.options, test_copy)
    contact_pages.add(app, clock, html, own, signed_in, _in, forms, signing, contact, answers, passing, Readings(database, clock, reader, switches), letters)
    assistant_pages.add(app, clock, html, own, signed_in, assistant)
    more_pages.add(app, clock, html, own, typed_form, _in, forms, letters, switches)

    if test_copy:
        @app.get("/practice-phone")
        def practice_phone():
            today = clock().date()
            rows = [[escape(phone), f"{at:%H:%M}", escape(words)] for phone, words, at in list(phones.messages) if clock() - at < timedelta(minutes=rule("code_minutes", today))]
            notices = [[one["client"], pages.day(one["at"]), escape(one["how"]), escape(one["address"] or "What we hold"), escape(text(one["name"], one["at"], what=one["what"]))] for one in signing.last_notices(20)]
            return HTMLResponse(pages.page("Practice phone", pages.said(text("practice_phone", today)) + (pages.table(["Phone", "Time", "Message"], rows, "Messages") if rows else pages.said(text("nothing_there", today)))
                                           + "<h2>Notices</h2>\n" + (pages.table(["Client", "Day", "How", "To", "Message"], notices, "Notices") if notices else pages.said(text("nothing_there", today)))))

    return app


def _in(part, name, number):
    """Looks a number up inside the open drawer. What is not there does not exist."""
    with suppress(StopIteration):
        return next(one for one in part if one[name] == number)
    raise NotFound


if __name__ == "__main__":
    import uvicorn

    data = PROJECT / "app-data"
    uvicorn.run(create_app(data, Clock(data / "clock.json").now, core=CoreAdmin(key=take_key()), documents=Documents(key=take_key(DOCUMENTS_KEY)), reader=Reader(key=take_key(READER_KEY))), host=HOST, port=PORT, log_level="warning")
