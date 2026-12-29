"""The fixed checks: who sees what, what the client sees, switches, second checks and the record. The answers are made up. No AI model runs."""
import re

from fastapi.testclient import TestClient

from app.facts import FACTS
from app.practice_assistant import switch_off
from app.practice_money import yes
from app.practice_portal import HOST, START, control_centre, words
from app.record import POR_1, POR_3
from app.rules import looks_hidden

MODEL = "Made-up answer"
NEXT_TOOL = ("headproduct", "Owen Delacourt", "Head of Product and Marketing", "Product and Marketing", "Active")  # their sign-in comes with the change agent
CLIENT = "FW1010"
AF = {"service", "clientcare", "teamleader", "headservice", "headcompliance", "dpo"}
ALLOWED = {  # written down a second time on purpose. The website has its own list
    "/clients": AF, f"/clients/{CLIENT}": AF, f"/clients/{CLIENT}/sees/": {"service"}, "/questions": AF | {"complaints"}, "/ai": {"teamleader", "headservice", "headcompliance"},
    "/texts": {"headservice", "headproduct", "headcompliance"}, "/tests": {"headservice"}, "/for-the-mlro": {"mlro", "senioraml"}}


class Staff:
    """The staff website beside a practice portal, with everybody's account and the partner that stands in for the control centre."""
    def __init__(self, portal, all_facts=FACTS, sets=None, crm_key=""):
        from app import staff, staff_accounts  # here, because the website knows the practice sets
        self.portal = portal
        clock = type("PortalClock", (), {"now": staticmethod(portal.now)})
        self.app = staff.create_app(portal.folder, clock, seconds=lambda: 0.0, sets=sets or {}, runs=lambda *_: [("Programs", "Not asked in a practice run")], all_facts=all_facts, passed=portal.passed, crm_key=crm_key)
        self.listed = [*staff_accounts.staff_list(staff.staff_file()), NEXT_TOOL]
        self.passwords = self.app.state.staff.set_up(self.listed)
        self.names = list(self.passwords)
        self.centre = control_centre.ControlCentre(portal.now, self.app.state.record.file, portal.folder / "control-centre" / "orders.jsonl", self.names)

    def browser(self):
        return TestClient(self.app, base_url=f"http://{HOST}:8009")

    def signed_in(self, name):
        browser = self.browser()
        browser.post("/sign-in", data={"name": name, "password": self.passwords[name]})
        return browser

    def answer(self, count=1, client="FW1001", job=POR_1, kind="How it works", **more):
        """Made-up answers in place of the AI's."""
        return [self.app.state.answers.add(job, client, "How long does a withdrawal take?", kind, ["CF01"], "A withdrawal takes up to 3 working days.", MODEL, **more) for _ in range(count)]


def _pc36(portal):
    staff, wrong, codes = Staff(portal), [], []
    client = portal.signed_in(CLIENT)
    client.post("/sign-in", data={"number": CLIENT, "password": "x"})
    code = portal.last_code()
    staff.answer()
    who = [*staff.names, "a client", "nobody"]
    for name in who:
        browser = staff.signed_in(name) if name in staff.passwords else staff.browser()
        if name == "a client":
            browser.post("/sign-in", data={"name": CLIENT, "password": "a practice password"})
        for address, allowed in ALLOWED.items():
            page = browser.get(address)
            opened = page.status_code == 200 and page.url.path == address
            right = opened if name in allowed else not opened and (page.url.path == "/sign-in" if name in ("a client", "nobody", "leaver") else page.status_code == 404)
            if not right:
                wrong.append(f"{name} {address}")
            if re.search(rf"\b{code}\b|scrypt", page.text) or any(f">{password}<" in page.text for password in staff.passwords.values()):
                codes.append(address)
        if name not in ("mlro", "senioraml", "a client", "nobody", "leaver"):
            page = browser.get("/for-the-mlro")
            wrong += [] if "MLRO" not in page.text and page.status_code == 404 and words(page).replace(name, "") else [f"{name} mlro"]
    other_way = portal.browser().post("/sign-in", data={"number": "service", "password": staff.passwords["service"]})
    refused = "/sign-in/code" in str(other_way.url) and portal.browser().get("/").url.path == "/sign-in" and _no_way_in(portal, staff)
    return not wrong and not codes and refused, (f"{len(who)} sign-ins on {len(ALLOWED)} pages: {len(wrong)} wrong {wrong[:3] if wrong else ''}. A password or code on a page: {len(codes)}. "
                                                 f"Staff and clients cannot use each other's sign-in: {yes(refused)}.")


def _no_way_in(portal, staff):
    """A member of staff types everything right on the client website, and any code: it stays closed."""
    browser = portal.browser()
    browser.post("/sign-in", data={"number": "service", "password": staff.passwords["service"]})
    browser.post("/sign-in/code", data={"code": portal.last_code()})
    return browser.get("/").url.path == "/sign-in"


def _shown_to_staff(page):
    return page.text.split('<div class="sees">')[-1].split("</main>")[0]


def _plain(part):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", part)).strip()


def _pc37(portal):
    staff, client = Staff(portal), portal.signed_in(CLIENT)
    portal.core.stop(CLIENT)  # something hidden is going on
    portal.wait(minutes=1)
    service, facts = staff.signed_in("service"), portal.arrived[CLIENT]
    addresses = ["", "accounts", *(f"accounts/{one['account']}" for one in facts["accounts"]), "requests", *(f"requests/{one['number']}" for one in facts["requests"]), "take-money-out", "messages", "details"]
    same = works = hidden = 0
    for address in addresses:
        page = service.get(f"/clients/{CLIENT}/sees/{address}")
        shown = _shown_to_staff(page)
        own = client.get(f"/{address}").text.split("</h1>")[1].split("</main>")[0]
        same += page.status_code == 200 and _plain(shown) == _plain(own)
        works += len(re.findall(r"<form|<(?:button|input|select|textarea)(?! disabled)\b", shown)) + sum(not link.startswith(f"/clients/{CLIENT}/sees/") for link in re.findall(r'href="([^"]+)"', shown))
        hidden += looks_hidden(_plain(shown)) or "hold " in _plain(shown).replace("we hold ", "").replace("We hold ", "")
    refused = all(service.post(f"/clients/{CLIENT}/sees/{address}", data={"words": "x"}).status_code in (404, 405) for address in ("messages", "take-money-out", "requests/W014/stop"))
    logged = [one for one in staff.app.state.helping.logged(CLIENT) if one["who"] == "service" and one["at"] == portal.now().isoformat()]
    right = same == len(addresses) and not works and not hidden and refused and len(logged) == len(addresses)
    return right, f"{same} of {len(addresses)} pages are the same as the client's. Buttons, forms or links out that work: {works}. Hidden words: {hidden}. A form sent by hand is refused: {yes(refused)}. Openings written down with name and time: {len(logged)}."


def _pc38(portal):
    staff = Staff(portal)
    switches, centre = staff.app.state.switches, staff.centre
    on_before = switches.may(POR_1)
    number = centre.order_off(POR_1)
    centre.order_off(POR_3, switch="on")
    centre.order_off(POR_3, tool="crm")
    portal.wait(minutes=1)
    staff.app.state.each_minute()
    confirmed = [line for line in centre.lines() if line["kind"] == "switch"]
    off = on_before and not switches.may(POR_1) and switches.may(POR_3) and [(line["job"], line["on"], line["who"], line.get("order")) for line in confirmed] == [(POR_1, False, "control centre", number)]
    to_a_person = switch_off(portal, staff)
    leader, head = staff.signed_in("teamleader"), staff.signed_in("headservice")
    tried = leader.post("/ai/switch", data={"job": POR_1, "on": "yes", "reason": "Tested again"})
    cannot = tried.status_code == 404 and not switches.may(POR_1) and 'name="on"' not in leader.get("/ai").text
    without = head.post("/ai/switch", data={"job": POR_1, "on": "yes", "reason": ""})
    needs = "Choose one of the three reasons." in words(without) and not switches.may(POR_1)
    head.post("/ai/switch", data={"job": POR_1, "on": "yes", "reason": "The cause is fixed"})
    on = switches.may(POR_1) and centre.lines()[-1] | {"on": True, "who": "headservice", "reason": "The cause is fixed"} == centre.lines()[-1] and not centre.refused()
    return off and to_a_person and cannot and needs and on, (f"Off after the order, within 1 minute, and confirmed with its number: {yes(off)}. An order \"on\" or for another tool changes nothing. teamleader cannot switch it on: {yes(cannot)}. "
                                             f"headservice needs a reason: {yes(needs)}, and then it is on: {yes(on)}. While it is off, a question goes to a person and the model is not asked: {yes(to_a_person)}.")


def _pc39(portal):
    staff = Staff(portal)
    numbers = staff.answer(11)
    staff.answer(2, job=POR_3, kind="Complaint")
    waiting = [one["number"] for one in staff.app.state.answers.to_check()]
    leader = staff.signed_in("teamleader")
    without = leader.post("/ai/check", data={"number": "A0001", "result": "wrong", "mistake": ""})
    needs = "one kind of mistake" in words(without) and len(staff.app.state.answers.to_check()) == len(waiting)
    leader.post("/ai/check", data={"number": "A0001", "result": "wrong", "mistake": "Wrong detail"})
    leader.post("/ai/check", data={"number": "A0006", "result": "right", "mistake": "Wrong detail"})
    nobody_else = staff.signed_in("headservice").post("/ai/check", data={"number": "A0011", "result": "right"}).status_code == 404
    checks = [(line["about"], line["result"], line.get("mistake"), line["who"]) for line in staff.centre.lines() if line["kind"] == "check"]
    recorded = checks == [(1, "wrong", "Wrong detail", "teamleader"), (6, "right", None, "teamleader")] and not staff.centre.refused()
    right = numbers == [f"A{number:04}" for number in range(1, 12)] and waiting == ["A0001", "A0006", "A0011", "P0001"] and needs and nobody_else and recorded
    return right, f"11 answers, and 2 messages that were passed on. Waiting: {', '.join(waiting)}. \"Wrong\" needs a kind: {yes(needs)}. Only teamleader can: {yes(nobody_else)}. Both checks are in the record: {yes(recorded)}."


def _pc40(portal):
    staff = Staff(portal)
    for kind in ("How it works", "Hidden matter", "Advice", "Other people"):
        staff.answer(kind=kind, recorded_as="Fixed text" if kind != "How it works" else None)
    staff.answer(kind="Own data", failed=("1",))  # not shown, so it is not done alone
    staff.answer(job=POR_3, kind="Danger", recorded_as="A message")
    staff.app.state.record.count_sentences(portal.now(), 5, 1)
    staff.centre.order_off(POR_1)
    portal.time = START.replace(hour=16, minute=59)
    staff.app.state.each_minute()
    early = any(line["kind"] == "day" for line in staff.centre.lines())
    portal.wait(minutes=2)
    for _ in range(3):
        staff.app.state.each_minute()
    lines, refused = staff.centre.lines(), staff.centre.refused()
    day = [line for line in lines if line["kind"] == "day"]
    counts = not early and [[line[name] for name in ("alone", "suggestions", "sentences", "not_shown")] for line in day] == [[5, 0, 5, 1]]
    fixed = [{name: value for name, value in line.items() if name in ("did", "from", "checks", "made_by", "model", "rules")} for line in lines if line.get("did", "").endswith("Fixed text")]
    alike = len(fixed) == 3 and fixed.count(fixed[0]) == 3
    return not refused and counts and alike, f"{len(lines)} lines read by the partner that stands in for the control centre: {len(refused)} refused {refused[:3] if refused else ''}. One line at 17:00 with the right counts: {yes(counts)}. Hidden matter, advice and other people look the same: {yes(alike)}."


CHECKS = {
    "PC36": ("Everybody on each staff page: only what the staff member may see. Staff and clients have separate sign-ins. No code and no password on a page", _pc36),
    "PC37": ("What the client sees: the same pages, nothing works, no hidden word, and each opening is written down", _pc37),
    "PC38": ("The order \"off\" works within 1 minute. teamleader cannot switch on. headservice can, with a reason", _pc38),
    "PC39": ("Of 11 answers, numbers 1, 6 and 11 wait for teamleader. \"Wrong\" needs one of the 9 kinds", _pc39),
    "PC40": ("The record of a day: no gap, no refused line, nothing of a client. Three kinds of fixed answers look the same", _pc40),
}
