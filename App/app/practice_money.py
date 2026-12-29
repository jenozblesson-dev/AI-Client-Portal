"""The fixed checks: asking for money, with the practice partner for core admin."""
import html
import re
from datetime import timedelta

from app.client import HOST
from app.practice_portal import START, Portal, shows, words
from app.rules import rule, text

FORM, SENT = "/take-money-out", "/take-money-out/sent/"


def key_of(page):
    found = re.search(r'name="key" value="([^"]+)"', page.text)
    return found and found[1]


def check_page(browser, account, amount, **typed):
    """The first page. The answer is the page to read, or the first page again with what is wrong."""
    return browser.post(FORM, data={"account": account, "told": "no"} | ({"everything": "yes"} if amount == "everything" else {"amount": amount}) | typed)


def ready(portal, browser, account, amount, **typed):
    """Everything up to the new code. Gives what the last page sends."""
    key = key_of(check_page(browser, account, amount, **typed))
    browser.post(f"{FORM}/code", data={"key": key})
    return {"key": key, "code": portal.last_code()}


def ask(portal, browser, account, amount, **typed):
    """A whole request. Gives the last page."""
    return browser.post(f"{FORM}/send", data=ready(portal, browser, account, amount, **typed))


def new_requests(portal):
    """What core admin has taken since the start, the newest last."""
    return sorted(number for number in portal.core.stages if number > "W021")


def received(page, number, aim):
    return text("request_received", START, number=number, aim=aim) in words(page)


def yes(value):
    return "yes" if value else "no"


def a11(portal, who, amount):
    browser = portal.signed_in(who)
    before = new_requests(portal)
    last = ready(portal, browser, portal.arrived[who]["accounts"][0]["account"], amount)
    pages = [browser.post(f"{FORM}/send", data=last) for _ in range(2)]
    new = set(new_requests(portal)) - set(before)
    right = len(new) == 1 and pages[0].content == pages[1].content and next(iter(new)) in pages[0].text
    return right, "One request, and the same page with the same number both times." if right else f"{len(new)} requests."


def _pc20(portal):
    browser = portal.signed_in("FW2001")
    page = ask(portal, browser, "AC2001-1", "2,500")
    first = received(page, "W022", "7 January 2027") and "We aim to pay it by 7 January 2027." in words(browser.get("/requests/W022")) and "W022" in browser.get("/requests").text
    portal.wait(minutes=1)
    in_drawer = "2,500.00 pounds" in words(browser.get("/requests/W022"))
    high = check_page(browser, "AC2001-1", "31374.01")
    refused = shows(high, "amount_too_high") and new_requests(portal) == ["W022"]
    return first and in_drawer and refused, f"Number and day as expected: {yes(first)}. In the next files: {yes(in_drawer)}. 31,374.01 refused and not sent: {yes(refused)}."


def _pc21(portal):
    browser = portal.signed_in("FW2001")
    last = ready(portal, browser, "AC2001-1", "2500")
    portal.server.shutdown()
    portal.server.server_close()
    page = browser.post(f"{FORM}/send", data=last)
    form = check_page(browser, "AC2001-1", "2500")
    portal.server = portal.core.serve(HOST, portal.server.server_port)
    portal.wait(minutes=1)
    closed = shows(page, "request_not_taken") and shows(form, "request_not_taken") and not new_requests(portal) and "W022" not in browser.get("/requests").text
    with Portal(core_seconds=0.5) as late:
        browser = late.signed_in("FW2001")
        last = ready(late, browser, "AC2001-1", "2500")
        late.core.slow = 1
        unsure = shows(browser.post(f"{FORM}/send", data=last), "request_unsure")
        late.core.slow = 0
        forgotten = not shows(browser.get(FORM), "form_kept")
        late.wait(minutes=1)
        there = "/requests/W022" in browser.get("/requests").text
        again = received(browser.post(f"{FORM}/send", data=last), "W022", "7 January 2027") and new_requests(late) == ["W022"]
    return closed and unsure and forgotten and there and again, (f"Closed: nothing saved, and nothing arrives later: {yes(closed)}. Too late: the page says that we do not know: {yes(unsure)}. "
                                                   f"The number is there with the next files: {yes(there)}. The same form again makes no second request: {yes(again)}.")


def _pc22(portal):
    browser = portal.signed_in("FW2001")
    last = ready(portal, browser, "AC2001-1", "2500")
    wrong = browser.post(f"{FORM}/send", data=last | {"code": f"{(int(last['code']) + 1) % 10 ** 6:06}"})
    first = shows(wrong, "code_wrong") and not new_requests(portal)
    second_try = shows(browser.post(f"{FORM}/send", data=last), "code_wrong") and not new_requests(portal)  # one try for each code
    browser.post(f"{FORM}/code", data={"key": last["key"]})
    old = last | {"code": portal.last_code()}
    for _ in range(rule("code_minutes", START) + 1):
        portal.wait(minutes=1)
        browser.post("/stay")
    late = shows(browser.post(f"{FORM}/send", data=old), "code_wrong") and not new_requests(portal)
    browser.post(f"{FORM}/code", data={"key": last["key"]})
    right = last | {"code": portal.last_code()}
    pages = [browser.post(f"{FORM}/send", data=right) for _ in range(2)]
    one = new_requests(portal) == ["W022"] and all("W022" in page.text for page in pages)
    return first and second_try and late and one, f"Wrong code: {'nothing' if first and second_try else 'sent'}. Old code: {'nothing' if late else 'sent'}. Twice with the right one: {len(new_requests(portal))} request."


def _pc23(portal):
    browser = portal.signed_in("FW1002")
    page = check_page(browser, "AC1002-1", "500", told="yes")
    portal.wait(minutes=1)
    case = [one for one in portal.crm.cases if one["client"] == "FW1002" and one["to"] == ["clientcare", "teamleader"]]
    right = shows(page, "scam_stop") and not key_of(page) and not new_requests(portal) and len(portal.crm.cases) == len(case) == 1
    for client in ("FW1002", "FW2001"):  # after 31 days without a call the sign-in counts for FW2001. The caller of FW1002 is only 10 days old
        portal.register(client)
    portal.wait(days=rule("phone_changed_days", START) + 1)
    check_page(portal.signed_in("FW1002"), "AC1002-1", "500", told="yes")
    portal.wait(days=10)
    pages = [ask(portal, portal.signed_in(client), account, "500") for client, account in (("FW1002", "AC1002-1"), ("FW2001", "AC2001-1"))]
    first = [portal.core.stages[number]["proof"] for number in ("W022", "W023")] == ["Call first", "The sign-in counts"] and "W022" in words(pages[0])
    return right and first, f"The warning stands there: {yes(shows(page, 'scam_stop'))}. A later request with \"no\" goes out with \"Call first\" and the usual words: {yes(first)}. Requests in core admin: {len(new_requests(portal))}. Cases for clientcare and teamleader after 1 minute: {len(case)}."


def _pc24(portal):
    clients = {"FW1004": "AC1004-1", "FW1002": "AC1002-1"}
    for client in clients:
        portal.register(client)
    portal.wait(days=rule("phone_changed_days", START) + 1)  # so that the registration itself is no longer new
    portal.crm.in_door("FW1004")["phone_changed_on"] = f"{portal.time - timedelta(days=10):%Y-%m-%d}"
    portal.arrive()
    pages, proofs = [], []
    for client, account in clients.items():
        page = ask(portal, portal.signed_in(client), account, "5000")
        number = new_requests(portal)[-1]
        proofs.append(portal.core.stages[number]["proof"])
        pages.append(re.sub(r"\d+ \w+ 2027", "a day", words(page)).replace(number, "a number").replace(portal.arrived[client]["for"], "a name"))
    right = proofs == ["Call first", "The sign-in counts"] and pages[0] == pages[1] and "a number" in pages[0]
    return right, f"Core admin gets \"{proofs[0]}\" for FW1004 and \"{proofs[1]}\" for FW1002. The words on the page are the same: {yes(pages[0] == pages[1])}."


def _pc25(portal):
    browser = portal.signed_in("FW1018")
    form = check_page(browser, "AC1018-1", "10000")
    page = ask(portal, browser, "AC1018-1", "10000")
    told = shows(form, "joint_agree") and shows(page, "joint_agree")
    marked = [portal.core.stages[number]["other_holder_must_agree"] for number in new_requests(portal)] == [True]
    return told and marked, f"The client is told: {yes(told)}. Core admin gets \"The other holder must agree\": {yes(marked)}."


def _pc26(portal):
    browser = portal.signed_in("FW1009")
    offered = html.unescape(browser.get(FORM).text)
    offer = shows(browser.get(FORM), "wise_offer") and all(answer in offered for answer in ("Book it for me", "I had one", "No, thank you"))
    unanswered = shows(check_page(browser, "AC1009-1", "10000"), "form_answers")
    form = check_page(browser, "AC1009-1", "10000", pension_wise="Book it for me")
    sums = "Tax 1,952.67 pounds" in words(form) and "You get 8,047.33 pounds" in words(form) and shows(form, "tax_estimate")
    ask(portal, browser, "AC1009-1", "10000", pension_wise="Book it for me")
    answer = [portal.core.stages[number]["pension_wise"] for number in new_requests(portal)] == ["Book it for me"]
    young = check_page(portal.signed_in("FW1007"), "AC1007-1", "5000", pension_wise="I had one", old_enough="yes")
    refused = shows(young, "pension_too_young") and len(new_requests(portal)) == 1
    return offer and unanswered and sums and answer and refused, (f"Pension Wise is offered, and an answer is needed: {yes(offer and unanswered)}. Tax 1,952.67 and 8,047.33 for the client: {yes(sums)}. "
                                                                  f"The answer reaches core admin: {yes(answer)}. FW1007 is refused: {yes(refused)}.")


CHECKS = {
    "PC20": ("2,500 pounds: a number and 7 January 2027. 31,374.01: refused, and nothing is sent", _pc20),
    "PC21": ("Core admin is closed: nothing is saved or sent later. It answers too late: the page says that we do not know, and there is one request", _pc21),
    "PC22": ("A wrong code: nothing. An old code: nothing. Twice with the right one: one request", _pc22),
    "PC23": ("Yes to the question about a caller: the warning, nothing is sent, and a case within 1 minute. A later no goes out with \"Call first\"", _pc23),
    "PC24": ("A phone number that is 10 days old: core admin must call first, and the client sees the usual words", _pc24),
    "PC25": ("A joint account: the client is told, and core admin knows that the other holder must agree", _pc25),
    "PC26": ("A first pension withdrawal: Pension Wise, tax 1,952.67, client 8,047.33. A client who is too young is refused", _pc26),
}
