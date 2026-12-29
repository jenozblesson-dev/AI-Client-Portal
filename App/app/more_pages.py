"""The other pages for clients: compare the options, the wishes form, my summary, and how we use AI."""
import hashlib
import secrets
from html import escape

from fastapi import Depends
from fastapi.responses import RedirectResponse, Response

from app import assistant_pages, client_pages, pages, summary, wishes
from app.allowed import COMPLAINT_STEPS, OPTIONS
from app.connections import NoAnswer
from app.record import POR_1
from app.rules import fill, text

COMPARE, WISHES, MINE, SUMMARY, HOW = "/options", "/wishes", "/wishes/mine", "/summary", "/how-we-use-ai"
COMPLAINT, DOCUMENTS = "/complaint", "/documents"
SECRET = secrets.token_hex(32)  # new at each start, so a link to a file lives no longer than the program


def options(today, own=(), help="options_help"):
    """The three options side by side, always in the same order."""
    rows = [[option + (" (yours)" if option in own else ""), "About " + fill(f"{{company_shares.{place}}}%", today)] for place, option in enumerate(OPTIONS, 1)]
    return pages.said(text(help, today)) + pages.table(["Option", "Part in company shares"], rows, "The three options") + client_pages.risk(today)


def _wishes_form(typed, today, problem=""):
    rows = "".join(f"""<fieldset><legend>Person {place}</legend>{''.join(f'<p><label>{name}<input name="{field}{place}" maxlength="{wishes.LONGEST}" autocomplete="off"{" inputmode=decimal" if field == "share" else ""} value="{escape(typed.get(f"{field}{place}", ""))}"></label></p>' for field, name in wishes.COLUMNS.items())}</fieldset>
""" for place in range(1, wishes.most(today) + 1))
    return f"""{pages.message(problem)}{pages.said(text("wishes_help", today))}<form method="post" action="{WISHES}" class="small" data-keep="{WISHES}/keep">
{rows}<button>Send the wishes form</button></form>
"""


def _my_wishes(last, today):
    if not last:
        return pages.said(text("nothing_there", today)) + f'<p><a href="{WISHES}">Wishes form</a></p>\n'
    rows = [[escape(row[name]) for name in wishes.COLUMNS] for row in last["people"]]
    return pages.facts([("Sent on", pages.day(last["day"]))]) + pages.table(list(wishes.COLUMNS.values()), rows, "My wishes") + f'<p><a href="{WISHES}">Send a new one</a></p>\n'


def _key(session, kind):
    """The address of a file belongs to one client and one visit. Everybody else gets the page for an address that does not exist."""
    return hashlib.sha256(f"{SECRET} {session.client} {session.visit} {kind}".encode()).hexdigest()[:32]


def add(app, clock, html, own, typed_form, find, forms, letters, switches):
    tabs = {"Wishes form": "/details", "My wishes": "/details", "My documents": "/messages", "My summary": "/messages", "My complaint": "/messages", "How we use AI": "/messages"}

    def show(mine, title, body):
        return html(title, body, session=mine[0], tab=tabs.get(title, "/accounts"), name=mine[1]["for"])

    def with_pension(mine=Depends(own)):
        if not wishes.has_pension(mine[1]):
            find((), "account", "")  # the same page as for an address that does not exist
        return mine

    @app.get(COMPARE)
    def compare(mine=Depends(own)):
        return show(mine, "Compare the options", options(clock().date(), {one["option"] for one in mine[1]["accounts"]}))

    @app.get(HOW)
    def how(mine=Depends(own)):
        today = clock().date()
        return show(mine, "How we use AI", "".join(pages.said(text(name, today)) for name in (*assistant_pages.notices(switches), "ai_sees" if switches.passed(POR_1) else "ai_sees_words", "auto_checks")) + f'<p><a href="/ask">{assistant_pages.title(switches)}</a></p>\n')

    @app.get(WISHES)
    def wishes_page(mine=Depends(with_pension)):
        kept = forms.kept(mine[0], WISHES)
        return show(mine, "Wishes form", (pages.said(text("form_kept", clock().date())) if kept else "") + _wishes_form(kept or {}, clock().date()) + f'<p><a href="{MINE}">My wishes</a></p>\n')

    @app.get(MINE)
    def my_wishes(mine=Depends(with_pension)):
        return show(mine, "My wishes", _my_wishes(letters.last(mine[0]), clock().date()))

    @app.post(f"{WISHES}/keep")
    def keep(form=Depends(typed_form), mine=Depends(with_pension)):
        forms.keep(mine[0], WISHES, wishes.fields(form, clock().date()))
        return Response(status_code=204)

    @app.post(WISHES)
    def send(form=Depends(typed_form), mine=Depends(with_pension)):
        today = clock().date()
        typed = wishes.fields(form, today)
        problem = wishes.problem(typed, today)
        if problem:
            forms.keep(mine[0], WISHES, typed)
            return show(mine, "Wishes form", _wishes_form(typed, today, problem))
        letters.send(*mine, typed)
        forms.forget(mine[0], WISHES)
        return RedirectResponse(f"{WISHES}/sent", status_code=303)

    @app.get(f"{WISHES}/sent")
    def sent(mine=Depends(with_pension)):
        return show(mine, "Wishes form", pages.message(text("wishes_received", clock().date())))

    @app.get(SUMMARY)
    def summary_page(mine=Depends(own)):
        links = "".join(f'<li><a class="button quiet" href="{SUMMARY}/{_key(mine[0], kind)}.{kind}">{name}</a></li>' for kind, (name, _, _) in summary.KINDS.items())
        return show(mine, "My summary", pages.said(text("summary_label", clock().date())) + f'<ul class="bar">{links}</ul>\n')

    @app.get(SUMMARY + "/{name}")
    def download(name: str, mine=Depends(own)):
        for kind, (_, media, make) in summary.KINDS.items():
            if secrets.compare_digest(name.encode(), f"{_key(mine[0], kind)}.{kind}".encode()):
                today = clock().date()
                return Response(make(mine[1], today), media_type=media, headers={"Content-Disposition": f'attachment; filename="My summary {today}.{kind}"'})
        find((), "file", name)

    @app.get(COMPLAINT)
    def complaint(mine=Depends(own)):
        """How far it is: the day and one fixed sentence. The outcome stands only in our letter."""
        today = clock().date()
        steps = [(pages.day(one["day"]), escape(text(COMPLAINT_STEPS[one["update"]], today))) for one in mine[1].get("complaints", [])]
        return show(mine, "My complaint", pages.facts(steps) if steps else pages.said(text("nothing_there", today)))

    def my_documents(mine, body, name="documents_notice"):
        return show(mine, "My documents", body + pages.said(text(name, clock().date())))

    @app.get(DOCUMENTS)
    def documents_page(mine=Depends(own)):
        """Everybody reads the same sentence below the list, so a file that is missing says nothing."""
        try:
            there = app.state.documents.of(mine[0].client)
        except NoAnswer:
            return my_documents(mine, "", "documents_not_now")
        rows = [[pages.day(one["made_on"]), f'<a href="{DOCUMENTS}/{one["document_id"]}">{one["kind"]}</a>', one["account"]] for one in there]
        return my_documents(mine, pages.table(["Day", "Document", "Account"], rows, "My documents") if rows else "")

    @app.get(DOCUMENTS + "/{number}")
    def document(number: str, mine=Depends(own)):
        try:
            found = app.state.documents.file(mine[0].client, number)
        except NoAnswer:
            return my_documents(mine, "", "documents_not_now")
        if found is None:
            find((), "document", number)
        return Response(found, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{number}.pdf"'})
