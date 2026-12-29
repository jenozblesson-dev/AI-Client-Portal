"""The pages "My details" and "Messages"."""
from dataclasses import replace
from html import escape

from fastapi import Depends, File, Form, UploadFile
from fastapi.responses import RedirectResponse, Response

from app import assistant_pages, client_pages, filling, pages, papers, reading
from app.contact import FIELDS, MESSAGE, in_words, looks_right, told
from app.rules import rule, text

TITLE, ADDRESS, PROOF = "Messages", "/messages", "/details/address/paper"
FORM_OF = {field: form for form, field in filling.DETAILS.items()}
A_KIND = {"address": "an address", "phone": "a phone number", "email": "an email address"}


def typed_boxes(street: str = Form(""), town: str = Form(""), postcode: str = Form("")):
    return {"street": " ".join(street.split()), "town": " ".join(town.split()), "postcode": " ".join(postcode.split())}


def add(app, clock, html, own, signed_in, find, forms, signing, contact, answers, passing, readings, letters):
    def say(name, **gaps):
        return text(name, clock().date(), **gaps)

    # Details

    @app.get("/details")
    def details(mine=Depends(own)):
        session, drawer = mine
        return html("My details", client_pages.details(drawer, signing.visits(session), clock().date(), contact.open_changes(session, drawer), (letters.last(session) or {}).get("day")), session=session, tab="/details", name=drawer["for"])

    def change_page(mine, field, typed, problem="", words=""):
        title, box = f"Change my {in_words(field)}", {"address": 'autocomplete="street-address"', "phone": 'type="tel" autocomplete="tel"', "email": 'type="email" autocomplete="email"'}[field]
        body = f"""{pages.message(problem)}{words}{pages.facts([("We hold today", escape(mine[1]["contact"][field]))])}<form method="post" action="/details/{field}" class="small" data-keep="/details/{field}/keep" novalidate>
<p><label>New {in_words(field)}<input name="new" value="{escape(typed)}" {box}></label></p>
{pages.said(say("change_call"))}<button>Send the change</button></form>
{send_a_proof() if field == "address" else ""}<p><a href="/details">Go back</a></p>
"""
        return html(title, body, session=mine[0], tab="/details", name=mine[1]["for"])

    # A proof of address that fills in the form

    def send_a_proof(problem=""):
        return f"""<h2>Send a proof of address</h2>
{pages.message(problem)}{pages.said(say("paper_fills"))}{pages.said(say("paper_help"))}<form method="post" action="{PROOF}" enctype="multipart/form-data" class="small">
<p><label>Paper<input type="file" name="paper" accept="{client_pages.PAPERS}" required></label></p>
<button>Send a proof of address</button></form>
"""

    def proof_page(mine, typed, notes, problem="", from_the_paper=()):
        rows = "".join(f"""<p><label>{words}<input name="{name}" value="{escape(typed.get(name, ""))}" maxlength="100" autocomplete="off"></label>{f'<span class="note">Read from your paper</span>' if name in from_the_paper else ""}</p>\n"""
                       for name, words in reading.BOXES.items())
        return html("Change my address", f"""{pages.message(problem)}{"".join(pages.said(say(name)) for name in notes)}{pages.facts([("We hold today", escape(mine[1]["contact"]["address"]))])}<form method="post" action="{PROOF}/send" class="small" data-keep="{PROOF}/keep">
{rows}{pages.said(say("change_call"))}<button>Send the change</button></form>
<p><a href="/details">Go back</a></p>
""", session=mine[0], tab="/details", name=mine[1]["for"])

    @app.post(PROOF)
    def send_proof(paper: UploadFile = File(None), mine=Depends(own)):
        today = clock().date()
        data = paper.file.read(papers.most_bytes(today) + 1) if paper else b""
        kind = papers.ending(data, today)
        if not kind:
            return html("Change my address", send_a_proof(say("paper_unreadable")), session=mine[0], tab="/details", name=mine[1]["for"])
        readings.start(mine[0], contact.send_paper(mine[0], paper.filename or "", data, kind))
        forms.forget(mine[0], PROOF)
        return RedirectResponse(PROOF, status_code=303)

    @app.get(PROOF)
    def proof(mine=Depends(own)):
        if not readings.paper(mine[0]):
            return RedirectResponse("/details/address", status_code=303)
        kept = forms.kept(mine[0], PROOF)
        if kept:
            return proof_page(mine, kept, ["form_kept"])
        state, boxes = readings.look(mine[0])
        if state == reading.WAITS:
            return html("Change my address", f'<div data-working-at="{PROOF}/done" role="status">{pages.said(say("paper_reading"))}</div>\n<p><a href="{PROOF}">Look again</a></p>\n', session=mine[0], tab="/details", name=mine[1]["for"])
        read = [name for name, value in boxes.items() if value]
        notes = {reading.OFF: ["paper_type_in"], reading.NOT_IN_TIME: ["paper_not_read"]}.get(state) or (["paper_read"] if read else []) + (["box_not_read"] if len(read) < len(boxes) else [])
        return proof_page(mine, boxes, notes, from_the_paper=read)

    @app.get(f"{PROOF}/done")
    def proof_done(session=Depends(signed_in)):
        return {"done": not readings.paper(session) or readings.look(session)[0] != reading.WAITS}

    @app.post(f"{PROOF}/keep")
    def keep_proof(form=Depends(typed_boxes), session=Depends(signed_in)):
        return _keep(session, PROOF, form)

    @app.post(f"{PROOF}/send")
    def send_from_proof(form=Depends(typed_boxes), mine=Depends(own)):
        session, drawer = mine
        paper, new = readings.paper(session), ", ".join(form.values())
        if not paper:
            return RedirectResponse("/details/address", status_code=303)
        if not all(form.values()) or not looks_right("address", new):
            return proof_page(mine, form, [], say("detail_wrong", what=A_KIND["address"]))
        if new == drawer["contact"]["address"]:
            return proof_page(mine, form, [], say("detail_same"))
        contact.ask_for_change(session, drawer, "address", new, paper=paper["paper"])
        forms.forget(session, PROOF)
        forms.forget(session, "address")
        readings.forget(session)
        return RedirectResponse("/details", status_code=303)

    def known(field):
        return find([{"name": name} for name in FIELDS], "name", field)["name"]

    @app.get("/details/{field}")
    def change(field: str, mine=Depends(own)):
        kept = forms.kept(mine[0], known(field))
        return change_page(mine, field, (kept or {}).get("new", ""), words=pages.said(say(forms.note(mine[0], field))) if kept else "")

    @app.post("/details/{field}/keep")
    def keep_change(field: str, new: str = Form(""), session=Depends(signed_in)):
        return _keep(session, known(field), {"new": new})

    @app.post("/details/{field}")
    def send_change(field: str, new: str = Form(""), mine=Depends(own)):
        session, drawer = mine
        new = " ".join(new.split())
        if not looks_right(known(field), new):
            return change_page(mine, field, new, say("detail_wrong", what=A_KIND[field]))
        if new == drawer["contact"][field]:
            return change_page(mine, field, new, say("detail_same"))
        contact.ask_for_change(session, drawer, field, new)
        answers.decide(session.client, FORM_OF[field], {"new": new})
        forms.forget(session, field)
        return RedirectResponse("/details", status_code=303)

    # Messages

    def _keep(session, kind, fields):
        if any(fields.values()):
            forms.keep(session, kind, fields, longest=rule("message_letters", clock()))
        else:
            forms.forget(session, kind)
        return Response(status_code=204)

    def message_page(mine, typed="", problem="", paper_words="", words=""):
        session, drawer = mine
        contact.opened(session, drawer)
        return html(TITLE, client_pages.messages(drawer, typed, clock().date(), told(contact.database, session.client, drawer, clock()), problem, paper_words, words, contact.papers(session), assistant_pages.READY.items()), session=replace(session, news=0), tab=ADDRESS, name=drawer["for"])

    @app.get(ADDRESS)
    def messages(paper: str = "", mine=Depends(own)):
        kept = forms.kept(mine[0], MESSAGE)
        return message_page(mine, (kept or {}).get("words", ""), paper_words=say("paper_received") if paper == "received" else "", words=pages.said(say(forms.note(mine[0], MESSAGE))) if kept else "")

    @app.get(f"{ADDRESS}/papers")
    def papers_i_sent(mine=Depends(own)):
        """Every paper has the same word, whatever was found in it."""
        rows = [[pages.day(one["day"]), escape(one["name"]), "Received"] for one in contact.papers(mine[0])]
        body = pages.table(["Day", "Paper", "Status"], rows, "Papers I sent") if rows else pages.said(say("nothing_there"))
        return html("Papers I sent", body + f'<p><a href="{ADDRESS}">Go back</a></p>\n', session=mine[0], tab=ADDRESS, name=mine[1]["for"])

    @app.post(f"{ADDRESS}/keep")
    def keep_message(words: str = Form(""), session=Depends(signed_in)):
        return _keep(session, MESSAGE, {"words": words})

    @app.post(ADDRESS)
    def send_message(words: str = Form(""), mine=Depends(own)):
        words = words.replace("\r\n", "\n").strip()
        problem = contact.message_problem(words)
        if problem:
            return message_page(mine, words, problem)
        passing.message(*mine, words)
        answers.decide(mine[0].client, filling.MESSAGE, {"words": words})
        forms.forget(mine[0], MESSAGE)
        return RedirectResponse(ADDRESS, status_code=303)

    @app.post(f"{ADDRESS}/paper")
    def send_paper(paper: UploadFile = File(None), mine=Depends(own)):
        today = clock().date()
        data = paper.file.read(papers.most_bytes(today) + 1) if paper else b""
        kind = papers.ending(data, today)
        if not kind:
            return message_page(mine, paper_words=say("paper_unreadable"))
        contact.send_paper(mine[0], paper.filename or "", data, kind)
        return RedirectResponse(f"{ADDRESS}?paper=received", status_code=303)
