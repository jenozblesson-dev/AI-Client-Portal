"""The page "Write to us" with the box and the five ready answers that need no AI. After a passed try of POR-1 it is "Ask a question"."""
from html import escape

from fastapi import Depends, Form
from fastapi.responses import JSONResponse, RedirectResponse

from app import client_pages, facts, pages
from app.record import POR_1, POR_2
from app.rules import shown, text

TITLE, WRITE, ADDRESS = "Ask a question", "Write to us", "/ask"
READY = {"worth": "What is it worth?", "money": "Where is my money?", "details": "How do I change my details?", "person": "How do I reach a person?", "how": "How do things work?"}


def title(switches):
    return TITLE if switches.passed(POR_1) else WRITE


def how_things_work(known, today):
    """The approved client facts by topic. The same page for every client."""
    usable, topics = facts.usable(today, known), {}
    for one in known:
        if one["id"] in usable:
            topics.setdefault(one["topic"], []).append(usable[one["id"]])
    return "".join(f"<h3 class=\"topic\">{escape(topic)}</h3>\n<ul class=\"topic\">" + "".join(f"<li>{escape(words)}</li>\n" for words in lines) + "</ul>\n" for topic, lines in topics.items()) or pages.said(text("nothing_there", today))


def _ready(name, drawer, today, known):
    """The facts of the client, by code. This also works when the AI is off."""
    if name == "worth":
        return client_pages.account_list(drawer, today) + client_pages.risk(today)
    if name == "money":
        late = [(one["number"], escape(text("request_late", today, aim=pages.day(one["aim"])))) for one in drawer["requests"] if one["late"]]
        return client_pages.request_list(drawer, today) + (pages.facts(late) if late else "")
    if name == "details":
        links = "".join(f'<li><a href="/details/{field}">Change my {words}</a></li>' for field, words in (("address", "address"), ("phone", "phone number"), ("email", "email address")))
        return pages.said(text("change_call", today)) + f"<ul>{links}</ul>\n" + pages.said(text("bank_new", today))
    if name == "how":
        return how_things_work(known, today)
    return pages.facts([("Phone", escape(shown("client_phone", today))), ("Open", escape(shown("phone_hours", today))), ("Message", '<a href="/messages">Write to us</a>')])


FORMS = '<ul class="bar">' + "".join(f'<li><a class="button quiet" href="{address}">{words}</a></li>' for address, words in (("/take-money-out", "Take money out"), ("/requests", "Stop a request"), ("/details", "Change my details"))) + "</ul>\n"


def notices(switches):
    """The texts that say what the AI does here."""
    return ("ai_notice",) if switches.passed(POR_1) else ("write_notice", *["write_forms"] * switches.passed(POR_2))


def box(today, switches, heading=True):
    """The box, also on the Home page. Until a try with the real AI model is passed, a person answers, and 999 and the Samaritans always stand above it."""
    answers = switches.passed(POR_1)
    head = f"<h2>{title(switches)}</h2>\n" if heading or not answers else ""
    notice = "".join(pages.said(text(name, today)) for name in notices(switches))
    return f"""<section class="write">{head}{notice}<form method="post" action="{ADDRESS}" class="small ask">
<p><label>{"Your question" if answers else "Your words"}<textarea name="question" rows="2" maxlength="1000" required></textarea></label></p>
<button>{"Ask" if answers else "Send"}</button></form>
<p><a href="/how-we-use-ai">How we use AI</a></p></section>
"""


def entry_html(one, place, today):
    if not one.done.is_set():
        words = pages.said(text("assistant_queue", today, number=place) if place > 1 else text("assistant_works", today))
        return f'<li><strong>{escape(one.question)}</strong>\n<div class="answer" data-working="{one.number}" role="status">{words}<p><a href="{ADDRESS}">Look again</a></p></div></li>\n'
    html = pages.said(one.answer) if one.answer else ""
    if one.shown:
        html += pages.facts([(name[0].upper() + name[1:], escape(value) if value else escape(text("bank_none", today))) for name, value in one.shown])
    html += "".join(map(pages.said, one.fixed))
    if one.facts:
        html += '<p class="note">The facts:</p>\n<ul class="used">' + "".join(f"<li>{escape(fact)}</li>\n" for fact in one.facts) + "</ul>\n"
    if one.sources:
        html += f'<p class="note">From: {escape("; ".join(one.sources))}.</p>\n'
    if one.link:
        html += f'<p><a class="button" href="{one.link[0]}">{escape(one.link[1])}</a></p>\n'
    if one.forms:
        html += FORMS
    if one.offers:
        html += f'<form method="post" action="{ADDRESS}/person"><input type="hidden" name="number" value="{one.number}"><button class="quiet">Ask a person</button></form>\n'
    return f'<li><strong>{escape(one.question)}</strong>\n<div class="answer">{html}</div></li>\n'


def add(app, clock, html, own, signed_in, assistant):
    @app.get(ADDRESS)
    def ask_page(ready: str = "", mine=Depends(own)):
        session, drawer = mine
        today, entries = clock().date(), assistant.visit(session).entries
        buttons = "".join(f'<li><a class="button quiet" href="{ADDRESS}?ready={name}">{words}</a></li>' for name, words in READY.items())
        body = f'<ul class="bar">{buttons}</ul>\n' + (f"<h2>{READY[ready]}</h2>\n{_ready(ready, drawer, today, assistant.finder.facts)}" if ready in READY else "")
        body += f'<ul class="talk">{"".join(entry_html(one, assistant.place(one), today) for one in entries)}</ul>\n' if entries else ""
        return html(title(assistant.switches), body + box(today, assistant.switches, heading=False), session=session, tab="/messages", name=drawer["for"])

    @app.post(ADDRESS)
    def ask(question: str = Form(""), mine=Depends(own)):
        assistant.ask(*mine, question)
        return RedirectResponse(ADDRESS, status_code=303)

    @app.get(ADDRESS + "/done/{number}")
    def is_done(number: int, session=Depends(signed_in)):
        """The page looks if the answer is there. The answer itself never comes this way."""
        return JSONResponse({"done": all(one.done.is_set() for one in assistant.visit(session).entries if one.number == number)})

    @app.post(f"{ADDRESS}/person")
    def person(number: int = Form(0), mine=Depends(own)):
        assistant.to_a_person(*mine, number)
        return RedirectResponse(ADDRESS, status_code=303)
