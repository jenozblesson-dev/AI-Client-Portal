"""The pages on which a client asks for money or asks to stop a request."""
from html import escape

from fastapi import Depends, Form
from fastapi.responses import RedirectResponse, Response

from app import client_pages, pages, withdrawal
from app.connections import Closed, NoAnswer, NotAllowed, NotPossible
from app.filling import STOP, WITHDRAWAL
from app.rules import text
from app.signing import Pause, Wrong

TITLE, ADDRESS = "Take money out", "/take-money-out"


def kept(forms, session, now):
    """What was typed and not sent, and the sentence about it."""
    typed = forms.kept(session, TITLE)
    return typed or {}, pages.said(text(forms.note(session, TITLE), now)) if typed else ""


def add(app, clock, html, own, signed_in, typed_form, find, forms, asked, answers):
    """Adds the pages to the website. "asked" keeps the requests."""
    def show(mine, body, title=TITLE):
        return html(title, body, session=mine[0], tab="/accounts", name=mine[1]["for"])

    def say(name, **gaps):
        return text(name, clock().date(), **gaps)

    def first_page(mine, typed, problem="", words=""):
        return show(mine, client_pages.take_money(mine[1], typed, clock().date(), problem, words))

    def code_page(mine, key, problem=""):
        new = f'<form method="post" action="{ADDRESS}/code"><input type="hidden" name="key" value="{escape(key)}"><button class="quiet">Send a new code</button></form>\n'
        if problem:
            return show(mine, pages.message(problem) + new)
        return show(mine, f"""{pages.said(say("code_sent"))}<form method="post" action="{ADDRESS}/send" class="small"><input type="hidden" name="key" value="{escape(key)}">
<p><label>Code<input name="code" required inputmode="numeric" autocomplete="one-time-code"></label></p>
<button>Send the request</button></form>
{new}""" + ('<p><a href="/practice-phone" target="_blank">Open the practice phone</a> (test copy only)</p>\n' if app.state.test_copy else ""))

    def tell(why):
        if isinstance(why, NotAllowed):
            asked.key_refused()

    @app.exception_handler(withdrawal.Gone)
    def gone(request, error):
        return RedirectResponse(ADDRESS, status_code=303)  # the first page has what was typed

    @app.get(ADDRESS)
    def first(mine=Depends(own)):
        typed, words = kept(forms, mine[0], clock())
        return first_page(mine, typed, words=words)

    @app.post(f"{ADDRESS}/keep")
    def keep(form=Depends(typed_form), session=Depends(signed_in)):
        typed = withdrawal.fields(form)
        if any(typed.values()):
            forms.keep(session, TITLE, typed)
        else:
            forms.forget(session, TITLE)
        return Response(status_code=204)

    @app.post(ADDRESS)
    def check(form=Depends(typed_form), mine=Depends(own)):
        session, drawer = mine
        typed, told = withdrawal.fields(form), str(form.get(withdrawal.SCAM) or "")
        if told == "yes":
            asked.told_by_a_caller(session, typed)
            forms.forget(session, TITLE)
            return show(mine, pages.message(say("scam_stop")))
        forms.keep(session, TITLE, typed)
        problem = say("bank_new") if withdrawal.names_a_bank_account(form) else withdrawal.problem(drawer, typed, told, clock().date())
        if problem:
            return first_page(mine, typed, problem)
        try:
            key, one = asked.prepare(session, drawer, typed)
        except NotPossible as why:
            return first_page(mine, typed, say(withdrawal.REFUSALS[f"{why}"]))
        except (Closed, NoAnswer) as why:  # it was only a sum, so nothing can have arrived
            tell(why)
            return show(mine, pages.message(say("request_not_taken")))
        return show(mine, client_pages.withdrawal_check(drawer, one.asked, one.estimate, clock().date())
                    + f'<form method="post" action="{ADDRESS}/code"><input type="hidden" name="key" value="{key}"><button>Get a code</button></form>\n<p><a href="{ADDRESS}">Change something</a></p>\n')

    @app.post(f"{ADDRESS}/code")
    def code(key: str = Form(""), mine=Depends(own)):
        try:
            asked.send_code(mine[0], key)
        except Pause:
            return show(mine, pages.message(say("signin_pause")))
        return code_page(mine, key)

    @app.post(f"{ADDRESS}/send")
    def send(key: str = Form(""), code: str = Form(""), mine=Depends(own)):
        try:
            number = asked.send(mine[0], key, code)
        except Wrong:
            return code_page(mine, key, say("code_wrong"))
        except Pause:
            return show(mine, pages.message(say("signin_pause")))
        except NotPossible as why:
            return first_page(mine, forms.kept(mine[0], TITLE) or {}, say(withdrawal.REFUSALS[f"{why}"]))
        except Closed as why:
            tell(why)
            return show(mine, pages.message(say("request_not_taken")))
        except NoAnswer:
            forms.forget(mine[0], TITLE)  # the first page would say that it was not sent, and nobody knows that
            return show(mine, pages.message(say("request_unsure")))
        answers.decide(mine[0].client, WITHDRAWAL, forms.kept(mine[0], TITLE) or {})
        forms.forget(mine[0], TITLE)
        return RedirectResponse(f"{ADDRESS}/sent/{number}", status_code=303)

    @app.get(ADDRESS + "/sent/{number}")
    def sent(number: str, mine=Depends(own)):
        one = asked.sent(mine[0], number)
        if not one:
            find((), "number", number)  # the same page as for an address that does not exist
        return show(mine, pages.message(say("request_received", number=number, aim=pages.day(one["aim"]))) + (pages.said(say("joint_agree")) if one["joint"] else "")
                    + "".join(client_pages.needed(asked_for, clock().date()) for asked_for in mine[1]["requests"] if asked_for["number"] == number)
                    + f'<p><a href="/requests/{number}">Open request {number}</a></p>\n')

    @app.post("/requests/{number}/stop")
    def stop(number: str, mine=Depends(own)):
        one = find(mine[1]["requests"], "number", number)
        if one["step"] in withdrawal.STOPPABLE:
            asked.stop(mine[0], one)
            answers.decide(mine[0].client, STOP, {"number": number})
        return RedirectResponse(f"/requests/{one['number']}", status_code=303)
