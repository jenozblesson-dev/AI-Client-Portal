"""The pages with which staff help: a client's sign-in, what the client sees, questions for us, what the AI did, and the texts.

Each page first asks access.py. Nothing here can send something in the name of a client, and no password or code is on any page."""
import re
import secrets
from datetime import datetime
from html import escape

from fastapi import Depends, Form
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException

from app import access, drawer, looking, pages
from app.access import OWNER
from app.answers import LOOKED, MISTAKES, NOT_LOOKED, SAYS
from app.facts import CHECKED, used_until
from app.helping import STEPS, WHY_CLOSED
from app.passing import GOES_TO, MAYBE
from app.record import POR_1
from app.rules import TEXTS, text
from app.signs import COMPLAINT
from app.switches import JOBS, REASONS_ON

MOST = 100  # lines in one list


def at(moment):
    return f"{pages.day(moment)}, {moment[11:16]}" if moment else "Never"


FINISHED = '<form method="post" action="/questions/{0}/done"><button class="quiet">Finished</button></form>'
COMPLAINT_OR_NOT = '<form method="post" action="/questions/{0}/complaint"><button class="quiet">It is a complaint</button></form>' + FINISHED.replace("Finished", "It is no complaint, and it is finished")


def add(app, clock, show, person, helping, looks, answers, switches, all_facts, close_answered, changes, crm):
    def only(names):
        """The page does not exist for anybody else."""
        def look(account=Depends(person)):
            if account["name"] not in names:
                raise HTTPException(404)
            return account
        return look

    # Help with the portal

    def finder(problem=""):
        return pages.message(problem) + """<form action="/clients/find" method="post" class="bar"><label>Client number <input name="number" required placeholder="FW1001" autocapitalize="characters" spellcheck="false"></label> <button>Find the client</button></form>
"""

    def known(client):
        if not re.fullmatch(r"FW\d{4}", client) or not looks.exists(client):
            raise HTTPException(404)
        return client

    @app.get("/clients")
    def clients(account=Depends(only(access.AF))):
        return show("Help with the portal", "<p>One client at a time. Ask for the client number.</p>\n" + finder(), account, "/clients")

    @app.post("/clients/find")
    def find(number: str = Form(""), account=Depends(only(access.AF))):
        client = number.strip().upper()
        if not re.fullmatch(r"FW\d{4}", client) or not looks.exists(client):
            return show("Help with the portal", finder("There is no client with this number in the portal."), account, "/clients")
        return RedirectResponse(f"/clients/{client}", status_code=303)

    def client_page(client, account, problem=""):
        one = helping.state(client)
        closed = one["closed_at"]
        rows = [("Registered", f"Yes, since {at(one['registered_at'])}" if one["registered_at"] else "No"), ("Last sign-in", at(one["last_at"])),
                ("Locked", f"Yes, until {one['pause_until']:%H:%M}" if one["pause_until"] else "No"), ("Access", f"Closed on {at(closed)} by {escape(one['closed_by'])}. {escape(one['closed_why'])}" if closed else "Open"),
                ("Call first", "Yes. The phone number is new, so no code went out" if one["call_first"] else "No")]
        html = pages.message(problem) + pages.facts(rows)
        if account["name"] in access.LOOKS:
            html += f'<p><a href="/clients/{client}/sees/">What the client sees</a></p>\n'
        if account["name"] in access.HELPS:
            possible = helping.possible(client)
            buttons = "".join(f'<button name="step" value="{step}" class="quiet">{STEPS[step]}</button> ' for step in possible if step != "close")
            html += "" if possible else "<p>This access is not opened again.</p>\n"
            html += "" if not buttons else f"""<section class="box mist"><h2>Help after a call back</h2>
<p>Call the client on the phone number that we hold and confirm who it is. After "Start again" and "Open access again" the client registers again.</p>
<form method="post" action="/clients/{client}/step"><p><label class="tick"><input type="checkbox" name="called" value="yes"> I called back on the number that we hold</label></p>
<p>{buttons}</p></form></section>
"""
            html += "" if "close" not in possible else f"""<section class="box mist"><h2>Close the access</h2>
<p>This works at once and needs no call back, because somebody with a stolen phone would answer it.</p>
<form method="post" action="/clients/{client}/step" class="bar"><label>Reason <select name="why"><option value="">Choose</option>{"".join(f"<option>{why}</option>" for why in WHY_CLOSED)}</select></label>
<button name="step" value="close" class="quiet">{STEPS["close"]}</button></form></section>
"""
        html += _of_client(client, account)
        return show(f"Client {client}", html, account, "/clients")

    def _of_client(client, account):
        """Group AG: questions, requests and messages, and what staff did."""
        try:
            found = looks.drawer(client)
        except drawer.NotNow:
            found = {"requests": [], "messages": []}
        asked = [[at(one["at"]), escape(one["question"]), escape(one["answer"]) if one["shown"] else f"Not shown: {escape(one['failed'])}"] for one in answers.of(client)]
        passed = [[at(one["at"]), escape(one["words"]), escape(one["about"]), (f"{escape(one['done_by'])}, " if one["done_by"] else "Answered, ") + at(one["done_at"]) if one["done_at"] else "Open"] for one in answers.for_people(client)]
        requests = [[one["number"], pages.day(one["asked_on"]), pages.pounds(one["asked"]), escape(one["step"])] for one in found["requests"]]
        messages = [[pages.day(one["day"]), "Client" if one["from"] == "client" else "Fernhaven", escape(one["words"])] for one in reversed(found["messages"])]
        done = [[at(one["at"]), escape(one["who"]), escape(one["what"])] for one in helping.logged(client)[:MOST]]
        parts = (("Questions to the assistant", ["Time", "Question", "Answer"], asked), ("Passed on to us", ["Time", "The client's words", "About", "Finished"], passed),
                 ("Requests", ["Request", "Asked on", "Amount", "Step"], requests), ("Messages", ["Day", "From", "Message"], messages), ("What staff did", ["Time", "Who", "What"], done))
        return "".join(f"<h2>{title}</h2>\n" + (pages.table(heads, rows[:MOST], title) if rows else "<p>None.</p>\n") for title, heads, rows in parts)

    @app.get("/clients/{client}")
    def one_client(client: str, account=Depends(only(access.AF))):
        return client_page(known(client), account)

    @app.post("/clients/{client}/step")
    def step(client: str, step: str = Form(""), called: str = Form(""), why: str = Form(""), account=Depends(only(access.HELPS))):
        known(client)
        if step not in helping.possible(client):
            raise HTTPException(404)
        if step == "close" and why not in WHY_CLOSED:
            return client_page(client, account, "Nothing has changed. Choose one of the three reasons.")
        if step != "close" and called != "yes":
            return client_page(client, account, "Nothing has changed. First call the client back on the number that we hold, and tick the box.")
        helping.step(step, client, account["name"], why)
        return RedirectResponse(f"/clients/{client}", status_code=303)

    @app.get("/clients/{client}/sees/{address:path}")
    def sees(client: str, address: str, account=Depends(only(access.LOOKS))):
        """The client's own pages. The opening is written down before anything shows."""
        known(client)
        helping.log(account["name"], client, "Opened what the client sees")
        try:
            title, body = looks.page(client, address)
        except looking.NoSuchPage:
            raise HTTPException(404) from None
        except drawer.NotNow:
            title, body = "Not now", pages.said(text("not_now", clock()))
        return show(f"What {client} sees: {title}", f'<p class="message">You look at the pages of {client}. Nothing on them works, and this opening was written down with your name. <a href="/clients/{client}">Go back</a></p>\n'
                    f'<ul class="bar">{looking.tabs(client)}</ul>\n<div class="sees">\n{body}</div>\n', account, "/clients")

    # Questions for us

    @app.get("/questions")
    def questions(account=Depends(only((*access.AG, access.COMPLAINTS)))):
        close_answered()
        waiting = [one for one in answers.for_people() if _sees_question(account, one)]
        rows = [[at(one["at"]), _client(one["client"], account), escape(one["words"]), ("<strong>The AI sees a sign, and it can be wrong</strong><br>" if one["by_ai"] else "<strong>Not looked at for danger</strong><br>" if one["look"] == NOT_LOOKED else "") + escape(one["about"]), escape(", ".join(one["places"])),
                 ((COMPLAINT_OR_NOT if one["about"] == MAYBE else FINISHED).format(one["id"]) if account["name"] in one["places"] else "") + _about_the_look(one)] for one in waiting]
        return show("Questions for us", "<p>What clients wrote to us. Read every message on the same working day, because the AI misses some signs and sees others that are not there. Signs of danger, a hard time or pressure stand at the top, then what the AI did not look at, then the oldest. Answer in the CRM. The question leaves this list by itself when your reply went out, or when you click \"Finished\".</p>\n"
                    + (pages.table(["Time", "Client", "The client's words", "About", "For", "Finished"], rows, "Questions for us") if rows else "<p>None. Everything is finished.</p>\n"), account, "/questions")

    def _about_the_look(one):
        """Everybody who reads the words can say that the AI missed a sign, or that it saw one that is not there."""
        if one["look"] != LOOKED or one["said"]:
            return ""
        says = "no danger" if one["by_ai"] else "missed"
        return f'<form method="post" action="/questions/{one["id"]}/look"><button name="says" value="{says}" class="quiet">{says.capitalize()}</button></form>'

    @app.post("/questions/{item}/look")
    def say_about_the_look(item: int, says: str = Form(""), account=Depends(only((*access.AG, access.COMPLAINTS)))):
        if says not in SAYS or not any(one["id"] == item and _sees_question(account, one) for one in answers.for_people()):
            raise HTTPException(404)
        answers.say_about_the_look(item, says, account["name"])
        return RedirectResponse("/questions", status_code=303)

    def _client(client, account):
        return f'<a href="/clients/{client}">{client}</a>' if account["name"] in access.AF else client

    def _sees_question(account, one):
        return account["name"] in access.AG or access.COMPLAINTS in one["places"]

    @app.post("/questions/{item}/done")
    def finished(item: int, account=Depends(only((*access.AG, access.COMPLAINTS)))):
        if not any(one["id"] == item and account["name"] in one["places"] for one in answers.for_people()):
            raise HTTPException(404)
        answers.done(item, account["name"])
        return RedirectResponse("/questions", status_code=303)

    @app.post("/questions/{item}/complaint")
    def complaint(item: int, account=Depends(only(access.AG))):
        """Customer Services decides that it is a complaint. The complaints team gets it with the day on which the client wrote."""
        if not any(one["id"] == item and one["about"] == MAYBE and account["name"] in one["places"] for one in answers.for_people()):
            raise HTTPException(404)
        _, about, places = GOES_TO[COMPLAINT]
        number = secrets.token_hex(16)
        one = answers.is_a_complaint(item, account["name"], about, places, number)
        if one:
            crm.send("message", one["client"], datetime.fromisoformat(one["at"]), words=one["words"], about=about, to=list(places), item=number, again=one["item"])
        return RedirectResponse("/questions", status_code=303)

    # Done by the AI

    def ai_page(account, problem=""):
        changed = switches.record.first_changed()
        warning = pages.message(f"Somebody changed the record for the control centre outside the tool. The change is at line {changed} or just before it.") if changed else ""
        name, html = account["name"], warning + pages.message(problem) + "<h2>Second checks</h2>\n<p>The first answer and then every fifth one wait here.</p>\n"
        waiting = answers.to_check()
        for one in waiting:
            html += pages.facts([("Number", one["number"]), ("Time", at(one["at"])), ("Job", JOBS[one["job"]]), ("The client's words", escape(one["question"])), ("Kind", escape(one["kind"])),
                                 ("Facts", "<br>".join(escape(f"{fact}") for fact in one["facts"]) or "None"), ("Answer", escape(one["answer"]))])
            if name in access.CHECKS:
                kinds = "".join(f"<option>{kind}</option>" for kind in MISTAKES)
                html += f"""<form method="post" action="/ai/check" class="bar"><input type="hidden" name="number" value="{one["number"]}"><button name="result" value="right" class="quiet">Right</button>
<label>Kind of mistake <select name="mistake"><option value="">Choose</option>{kinds}</select></label> <button name="result" value="wrong" class="quiet">Wrong</button></form>
"""
        html += "" if waiting else "<p>None.</p>\n"
        html += "<h2>Switches</h2>\n"
        html += "<p><strong>No job works alone now.</strong> A change could not be taken back. All jobs go on by themselves when the next change is live.</p>\n" if switches.is_stopped() else ""
        rows = []
        for job, one in switches.state().items():
            what = f"""<form method="post" action="/ai/switch"><input type="hidden" name="job" value="{job}">"""
            if one.get("waits"):
                button = "It comes back only with a new version" if job == POR_1 else "Nobody can switch it on before that"
            elif one["is_on"]:
                button = what + '<button name="on" value="no" class="quiet">Switch off</button></form>' if name in access.SWITCHES_ON else ""
            elif name in access.SWITCHES_ON:
                button = what + '<label>Reason <select name="reason"><option value="">Choose</option>' + "".join(f"<option>{reason}</option>" for reason in REASONS_ON) + '</select></label> <button name="on" value="yes" class="quiet">Switch on</button></form>'
            else:
                button = "Only the Head of Customer Services can switch it on"
            rows.append([job, JOBS[job], ("On" + (f", {escape(one['note'])}" if one.get("note") else "")) if one["is_on"] else "<strong>Off</strong>. " + escape(one.get("waits") or "A person does this work"), f"{escape(one['who'])}, {at(one['at'])}<br>{escape(one['reason'])}" if one["at"] else "", button])
        html += pages.table(["Job", "What it does", "Now", "Last change", "Switch"], rows, "Switches")
        missed = [[at(one["said_at"]), escape(one["client"]), escape(one["words"]), escape(one["said_by"])] for one in answers.missed()[:MOST]] if name == OWNER else []
        html += "<h2>Missed by the look for danger</h2>\n" + pages.table(["Time", "Client", "The client's words", "Who said so"], missed, "Missed by the look for danger") if missed else ""
        counted = [[job, escape(kind), f"{count}"] for (job, kind), count in sorted(answers.counts().items())]
        html += "<h2>Answers by kind</h2>\n" + (pages.table(["Job", "Kind", "How many"], counted, "Answers by kind", {2}) if counted else "<p>None.</p>\n")
        stopped = [[at(one["at"]), escape(one["question"]), "<br>".join(escape(f"{fact}") for fact in one["facts"]), escape(one["answer"]), escape(one["failed"])] for one in answers.not_shown()[:MOST]]
        return show("Done by the AI", html + "<h2>Answers that were not shown</h2>\n" + (pages.table(["Time", "The client's words", "Facts", "Answer", "Check that failed"], stopped, "Answers that were not shown") if stopped else "<p>None.</p>\n"),
                    account, "/ai")

    @app.get("/ai")
    def ai(account=Depends(only(access.AH))):
        return ai_page(account)

    @app.post("/ai/check")
    def check(number: str = Form(""), result: str = Form(""), mistake: str = Form(""), account=Depends(only(access.CHECKS))):
        problem = answers.check(number, account["name"], result, mistake if result == "wrong" else "")
        return ai_page(account, problem) if problem else RedirectResponse("/ai", status_code=303)

    @app.post("/ai/switch")
    def switch(job: str = Form(""), on: str = Form(""), reason: str = Form(""), account=Depends(only(access.SWITCHES_ON))):
        if job not in JOBS or on not in ("yes", "no"):
            raise HTTPException(404)
        if on == "yes" and reason not in REASONS_ON:
            return ai_page(account, "Choose one of the three reasons.")
        switches.turn(job, on == "yes", account["name"], reason)
        return RedirectResponse("/ai", status_code=303)

    # Texts and facts

    @app.get("/texts")
    def texts(account=Depends(only(access.TEXTS))):
        today = clock().date()
        facts = []
        for one in all_facts:
            until = used_until(one, today)
            by = "<br>".join(f"{escape(yes['who'])}, {pages.day(yes['day'])}" for yes in one["approved"]) or (escape(CHECKED) if one.get("checked") else "Nobody")
            facts.append([one["id"], escape(one["text"]), escape(one["document_owner"]), by, f"Until {pages.day(until)}" if until and until >= today else "<strong>Not used</strong>"])
        sentences = [[f"<code>{name}</code>", escape(max(one["words"], key=lambda words: words["from"] or "")["text"])] for name, one in TEXTS.items()]
        return show("Texts and facts", "<h2>Facts for the assistant</h2>\n<p>A fact is used only when its owner and headcompliance have approved it in the last 12 months. In the test copy a fact that nobody has ever approved is also used when it was checked for the test copy.</p>\n"
                    + pages.table(["Fact", "Sentence", "Owner", "Approved by", "Used"], facts, "Facts") + "<h2>Fixed texts</h2>\n" + pages.table(["Name", "Sentence"], sentences, "Fixed texts") + _changes(account), account, "/texts")

    def _changes(account):
        """What came through the door, the newest first, also what was refused. headservice also sees which answers were given with a rule that was taken back."""
        owner = account["name"] == access.OWNER
        rows = [[at(one["at"]), escape(one["id"]), escape(one["step"]), escape(one["result"]), escape(one["why"])] + [escape(", ".join(one.get("between", [])))] * owner for door in changes for one in reversed(door.state()["history"])]
        return "<h2>Changes from outside</h2>\n" + (pages.table(["Time", "Change", "Step", "Result", "Why"] + ["Answers in between"] * owner, rows[:MOST], "Changes from outside") if rows else "<p>None.</p>\n")

    def waiting(name):
        """How many messages this person still has to deal with."""
        close_answered()
        return sum(name in one["places"] for one in answers.for_people())
    return waiting
