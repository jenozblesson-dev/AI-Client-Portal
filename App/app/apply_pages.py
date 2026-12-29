"""The pages of "Become a client" and "Look at my application". They stand before the sign-in, so they know nothing about anybody."""
import secrets
from html import escape

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from app import applying, client_pages, pages, papers
from app.connections import NoAnswer
from app.rules import text
from app.signing import Pause, Wrong

TITLE, LOOK = "Become a client", "Look at my application"
COOKIE, BROWSER, STATUS = "portal_application", "portal_browser", "portal_status"
WHO = (("one", "Only me"), ("two", "Two people together"))
PRACTICE = '<p><a href="/practice-phone" target="_blank">Open the practice phone</a> (test copy only)</p>\n'


def add(app, clock, html, work, options, test_copy):
    def say(name, **gaps):
        return text(name, clock().date(), **gaps)

    def go(address, **cookies):
        answer = RedirectResponse(address, status_code=303)
        for name, value in cookies.items():
            answer.set_cookie(name, value, httponly=True, samesite="strict")
        return answer

    def step(request, needs=0):
        """The draft of this browser, or the address of the step that comes first. needs: 1 papers, 2 a form without a gap, 3 codes that went out."""
        draft = work.draft(request.cookies.get(COOKIE))
        if not draft:
            return None, go("/apply")
        if draft.sent:
            return None, go("/apply/received")
        for number, there, address in ((1, draft.papers, "/apply/papers"), (2, draft.ready, "/apply/form"), (3, draft.tokens, "/apply/check")):
            if needs >= number and not there:
                return None, go(address)
        return draft, None

    def field(label, name, value="", more="", note=""):
        return f'<p><label>{escape(label)}<input name="{name}" {more} value="{escape(value)}"></label>{note}</p>\n'

    def person(draft, place):
        return f"Person {place}" if draft.people > 1 else "You"

    # 1 The product

    def first_page(typed=None, problem=""):
        typed = typed or {}
        return html(TITLE, f"""{pages.message(problem)}{pages.said(say("apply_start"))}<form method="post" action="/apply" class="small">
<fieldset><legend>Product</legend>{client_pages.choice("product", [(one, one) for one in applying.PRODUCTS], typed)}</fieldset>
<fieldset><legend>Who applies?</legend>{client_pages.choice("who", WHO, typed)}</fieldset>
{pages.said(say("no_advice"))}<button>Go on</button></form>
<p><a href="/application">{LOOK}</a></p>
<p><a href="/sign-in">Go to Sign in</a></p>
""")

    @app.get("/apply")
    def apply():
        return first_page()

    @app.post("/apply")
    def choose(request: Request, product: str = Form(""), who: str = Form("")):
        typed = {"product": product, "who": who}
        if product not in applying.PRODUCTS or who not in dict(WHO):
            return first_page(typed, say("apply_choose"))
        if who == "two" and product != applying.ACCOUNT:
            return first_page(typed, say("apply_two"))
        browser = request.cookies.get(BROWSER) or secrets.token_urlsafe(16)
        return go("/apply/papers", **{COOKIE: work.start(browser[:40], product, 2 if who == "two" else 1), BROWSER: browser[:40]})

    # 2 The papers

    def papers_page(draft, problem=""):
        rows = "".join(f"""<fieldset><legend>{person(draft, place)}</legend>
<p><label>Photo ID<input type="file" name="photo_id{place}" accept="{client_pages.PAPERS}" required></label></p>
<p><label>Proof of address<input type="file" name="proof{place}" accept="{client_pages.PAPERS}" required></label></p></fieldset>
""" for place in range(1, draft.people + 1))
        return html(TITLE, f"""{pages.message(problem)}{pages.said(say("apply_papers"))}{pages.said(say("paper_help"))}<form method="post" action="/apply/papers" enctype="multipart/form-data" class="small">
{rows}<button>Send the papers</button></form>
<p><a href="/apply">Start again</a></p>
""")

    @app.get("/apply/papers")
    def ask_papers(request: Request):
        draft, elsewhere = step(request)
        return elsewhere or papers_page(draft)

    @app.post("/apply/papers")
    def take_papers(request: Request, photo_id1: UploadFile = File(None), proof1: UploadFile = File(None), photo_id2: UploadFile = File(None), proof2: UploadFile = File(None)):
        draft, elsewhere = step(request)
        if elsewhere:
            return elsewhere
        today, files = clock().date(), []
        given = [(applying.PHOTO, 1, photo_id1), (applying.PROOF, 1, proof1), (applying.PHOTO, 2, photo_id2), (applying.PROOF, 2, proof2)]
        for kind, place, paper in given[:2 * draft.people]:
            data = paper.file.read(papers.most_bytes(today) + 1) if paper else b""
            ending = papers.ending(data, today)
            if not ending:
                return papers_page(draft, say("paper_unreadable"))
            files.append((kind, place, (paper.filename or "")[:100], data, ending))
        try:
            work.take_papers(draft, files)
        except applying.Paused:
            return papers_page(draft, say("apply_pause"))
        return go("/apply/form")

    # 3 The form

    def form_page(draft, typed, notes=(), read=(), problem=""):
        def box(name, label, more=""):
            value = typed.get(name, "")
            longest = applying.LONGEST.get(name.rstrip("12"), 60)
            return field(label[0].upper() + label[1:], name, value, f'maxlength="{longest}" autocomplete="off"{more}', '<span class="note">Read from your paper</span>' if name in read else "")
        people = "".join(f"<fieldset><legend>{person(draft, place)}</legend>\n" + "".join(box(f"{name}{place}", words, {"date_of_birth": f' type="date" max="{clock().date()}"', "phone": ' type="tel"'}.get(name, "")) for name, words in applying.PERSON.items())
                         + "</fieldset>\n" for place in range(1, draft.people + 1))
        chosen = {name: client_pages.choice(name, [(one, one) for one in several], typed) for name, (_, several) in applying.CHOICES.items()}

        def tick(name, words):
            return f'<label class="tick"><input type="checkbox" name="{name}" value="yes"{" checked" if typed.get(name) == "yes" else ""}>{escape(words)}</label>\n'
        tax = f"""<fieldset><legend>National Insurance number</legend>
{box("ni_number", applying.REST["ni_number"])}{tick(applying.NO_NI, "I do not have a National Insurance number.")}</fieldset>
""" if draft.product != applying.ACCOUNT else ""
        isa = f'<fieldset><legend>For an ISA</legend>\n{"".join(tick(name, words) for name, words in applying.TICKS.items())}</fieldset>\n' if draft.product == applying.ISA else ""
        return html(TITLE, f"""{pages.message(problem)}{"".join(pages.said(say(name)) for name in notes)}<form method="post" action="/apply/form" class="small">
{people}{box("email", applying.REST["email"], ' type="email"')}<fieldset><legend>How should we contact you?</legend>{chosen["prefers"]}</fieldset>
<h2>{escape(draft.product)}</h2>
{options(clock().date(), help="apply_options")}<fieldset><legend>Investment option</legend>{chosen["option"]}</fieldset>
<fieldset><legend>First payment</legend>{chosen["first_kind"]}{box("first_amount", "amount of the first payment in pounds", ' inputmode="decimal"')}</fieldset>
{box("amount", "total amount that you plan to invest, in pounds", ' inputmode="decimal"')}{box("money_from", "where does the money come from? Please use your own words")}{tax}{isa}{pages.said(say("no_advice"))}<button>Go on</button></form>
<p><a href="/apply">Start again</a></p>
""")

    @app.get("/apply/form")
    def form(request: Request):
        draft, elsewhere = step(request, 1)
        if elsewhere:
            return elsewhere
        if draft.typed:
            return form_page(draft, draft.typed)
        read = work.look(draft)
        if read is None:
            return html(TITLE, f'<div data-working-at="/apply/form/done" role="status">{pages.said(say("apply_reading"))}</div>\n<p><a href="/apply/form">Look again</a></p>\n')
        if not work.switches.may(applying.POR_6):
            return form_page(draft, {}, ["apply_type_in"])
        all_read = len(read) == len(applying.READ) * draft.people
        return form_page(draft, read, (["paper_read"] if read else []) + ([] if all_read else ["box_not_read" if draft.in_time else "paper_not_read"]), read)

    @app.get("/apply/form/done")
    def form_done(request: Request):
        draft, elsewhere = step(request, 1)
        return {"done": bool(elsewhere) or work.look(draft) is not None}

    @app.post("/apply/form")
    async def typed_form(request: Request):
        draft, elsewhere = step(request, 1)
        if elsewhere:
            return elsewhere
        typed = {name: value for name, value in (await request.form()).items() if isinstance(value, str)}
        missing, letters, one_phone = work.type(draft, typed)
        if draft.ready:
            return go("/apply/check")
        problem = say("apply_missing", what=", ".join(missing or letters)) if missing or letters else ""
        return form_page(draft, draft.typed, problem=" ".join(filter(None, [problem, say("apply_letters") if letters and not missing else "", say("apply_two_phones") if one_phone else ""])))

    # 4 Everything on one page, and the signature

    def check_page(draft, problem=""):
        form = applying.answers(draft, clock().date())
        rows = [("Product", form["product"]), ("Investment option", form["option"]), ("First payment", f"{form['first_kind']}, {form['first_amount']} pounds"), ("Total amount", f"{form['amount']} pounds"), ("Money from", form["money_from"]),
                ("Email address", form["email"]), ("Contact by", form["prefers"])]
        if draft.product != applying.ACCOUNT:
            rows.append(("National Insurance number", form["ni_number"] or "I do not have one"))
        if draft.product == applying.ISA:
            rows += [("Tax year", form["tax_year"]), ("For an ISA", " ".join(applying.TICKS.values()))]
        people = "".join(f"<h2>{person(draft, place)}</h2>\n" + pages.facts([(words[0].upper() + words[1:], escape(one.get(name) or draft.typed[f"{name}{place}"])) for name, words in applying.PERSON.items()]) for place, one in enumerate(form["people"], 1))
        return html(TITLE, f"""{pages.message(problem)}{people}<h2>The account</h2>
{pages.facts([(name, escape(value)) for name, value in rows])}{client_pages.risk(clock().date())}<p><a href="/apply/form">Change something</a></p>
<form method="post" action="/apply/check" class="small">
<p><label class="tick"><input type="checkbox" name="sign" value="yes">{escape(say("apply_sign"))}</label></p>
<button>Send me the code</button></form>
""")

    @app.get("/apply/check")
    def check(request: Request):
        draft, elsewhere = step(request, 2)
        return elsewhere or check_page(draft)

    @app.post("/apply/check")
    def codes(request: Request, sign: str = Form("")):
        draft, elsewhere = step(request, 2)
        if elsewhere:
            return elsewhere
        if sign != "yes":
            return check_page(draft, say("apply_tick"))
        try:
            work.send_codes(draft)
        except applying.Paused:
            return check_page(draft, say("apply_pause"))
        except Pause:
            return check_page(draft, say("signin_pause"))
        return go("/apply/code")

    @app.get("/apply/code")
    def code_page(request: Request):
        draft, elsewhere = step(request, 3)
        if elsewhere:
            return elsewhere
        rows = "".join(f'<p><label>Code{f" of person {place}" if draft.people > 1 else ""}<input name="code{place}" required inputmode="numeric" autocomplete="one-time-code"></label></p>\n' for place in range(1, draft.people + 1))
        return html(TITLE, f"""{pages.said(say("apply_code"))}<form method="post" action="/apply/code" class="small">
{rows}<button>Send the application</button></form>
<p><a href="/apply/check">Go back</a></p>
{PRACTICE if test_copy else ""}""")

    @app.post("/apply/code")
    def send(request: Request, code1: str = Form(""), code2: str = Form("")):
        draft, elsewhere = step(request, 2)
        if elsewhere:
            return elsewhere
        try:
            work.send(draft, [code1, code2][:draft.people])
        except Wrong:
            return check_page(draft, say("apply_wrong_code"))
        except Pause:
            return check_page(draft, say("signin_pause"))
        except applying.Paused:
            return check_page(draft, say("apply_pause"))
        return go("/apply/received")

    @app.get("/apply/received")
    def received(request: Request):
        draft = work.draft(request.cookies.get(COOKIE))
        if not draft or not draft.sent:
            return go("/apply")
        return html("Application received", f'{pages.said(say("apply_received", number=draft.sent))}<p><a href="/application">{LOOK}</a></p>\n')

    # How far it is

    def look_page(problem=""):
        return html(LOOK, f"""{pages.message(problem)}{pages.said(say("apply_look"))}<form method="post" action="/application" class="small">
{field("Number of the application", "number", more='required autocomplete="off" autocapitalize="characters" spellcheck="false"')}{field("Date of birth", "born", more=f'type="date" required max="{clock().date()}"')}<button>Go on</button></form>
<p><a href="/sign-in">Go to Sign in</a></p>
""")

    @app.get("/application")
    def look():
        return look_page()

    @app.post("/application")
    def ask_status(number: str = Form(""), born: str = Form("")):
        try:
            return go("/application/code", **{STATUS: work.ask_status(number, born)})
        except applying.Paused:
            return look_page(say("apply_pause"))
        except Pause:
            return look_page(say("signin_pause"))

    @app.get("/application/code")
    def status_code():
        return html(LOOK, f"""{pages.said(say("apply_look_sent"))}<form method="post" action="/application/code" class="small">
<p><label>Code<input name="code" required inputmode="numeric" autocomplete="one-time-code"></label></p>
<button>Look</button></form>
<p><a href="/application">Start again</a></p>
{PRACTICE if test_copy else ""}""")

    @app.post("/application/code")
    def status(request: Request, code: str = Form("")):
        try:
            word, sentence = applying.shown_status(*work.status(request.cookies.get(STATUS), code), clock().date())
        except (Wrong, Pause) as problem:
            return look_page(say("signin_pause" if isinstance(problem, Pause) else "signin_wrong"))
        except NoAnswer:
            return look_page(say("not_now"))
        answer = html(LOOK, f"<h2>{escape(word)}</h2>\n{pages.said(sentence) if sentence else ''}" + ('<p><a href="/register">Register</a></p>\n' if word.startswith("Open") else ""))
        answer.delete_cookie(STATUS)
        return answer
