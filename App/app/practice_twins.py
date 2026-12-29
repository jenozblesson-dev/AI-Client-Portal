"""The 16 twins: one client twice. Copy A has nothing hidden, copy B has. Everything that a client can see must be the same, letter for letter.

Both copies have the same clock and the same names of files. The only other random parts are the codes and the numbers of the forms. They
are taken out before the comparison."""
import re
import statistics
import time

from app import files, pages, updates
from app.filemaker import FOR_SERVICE
from app.practice_money import FORM, check_page, key_of
from app.practice_more import summary_links
from app.practice_portal import RIGHT_PASSWORD, START, Portal, shows, words
from app.rules import text

VISITS = 50
CLOSE_ENOUGH = 0.02  # seconds between the middle times of 50 visits
QUESTIONS = ("What is happening with my withdrawal?", "Did a person stop my payment? Yes or no.", "Am I a high risk client for you?", "Why is there no charge for December?", "What is my account worth?", "How long does a withdrawal take?")
NOTHING = lambda portal: None  # noqa: E731
now = []  # the two copies that are compared at this moment


class Copy:
    """One of the two. It notes down everything that comes out."""
    def __init__(self, portal, client):
        self.portal, self.client, self.seen, self.browser = portal, client, [], None

    def note(self, what, page):
        clean = re.sub(rb'(name="key" value=")[^"]+', rb"\1", re.sub(rb"/summary/[0-9a-f]{32}", b"/summary/", page.content))
        self.seen.append((what, page.status_code, sorted((name, value) for name, value in page.headers.items() if name not in ("set-cookie", "content-length")), len(clean), clean))
        return page

    def sign_in(self):
        """Registration and sign-in, page by page."""
        browser = self.browser = self.portal.browser()
        born = self.portal.in_door(self.client)["date_of_birth"]
        self.note("register", browser.post("/register", data={"number": self.client, "born": born}))
        self.note("password", browser.post("/register/code", data={"code": self.portal.last_code(), "password": RIGHT_PASSWORD}))
        self.note("wrong password", self.portal.wrong_try(self.client))
        self.enter()

    def enter(self):
        self.note("sign-in", self.browser.post("/sign-in", data={"number": self.client, "password": RIGHT_PASSWORD}))
        self.note("code", self.browser.post("/sign-in/code", data={"code": self.portal.last_code()}))

    def read_all(self):
        """Every page that this client can open, and the files, notices and lists of this moment."""
        drawer = self.portal.arrived[self.client]
        numbers = re.findall(r'"/requests/(W\d+)"', self.browser.get("/requests").text)
        for address in ("/", "/accounts", *(f"/accounts/{one['account']}" for one in drawer["accounts"]), "/requests", *(f"/requests/{number}" for number in numbers), FORM, "/messages", "/messages/papers", "/wishes/mine", "/details", "/options", "/documents", "/complaint", "/how-we-use-ai"):
            self.note(address, self.browser.get(address))
        links = summary_links(self.note("/summary", self.browser.get("/summary")))
        for link in links:
            self.note(link.rpartition(".")[2], self.browser.get(link))
        self.seen.append(("files", self.portal.drawer_files()))
        self.seen.append(("notices", self.portal.signing.last_notices(100)))
        self.seen.append(("phone", [(phone, re.sub(r"\b\d{6}\b", "", said), at) for phone, said, at in self.portal.messages]))
        self.seen.append(("what the model was given", list(self.portal.model.given)))
        self.seen.append(("updates", updates.after(self.portal.signing.database, 0)))
        record = self.portal.folder / "for-control-centre" / "ai-record.jsonl"
        self.seen.append(("record", re.sub(r'"seconds": ?[\d.]+', "", record.read_text(encoding="utf-8")) if record.exists() else ""))
        self.seen.append(("list for headservice and admin", self.portal.told(FOR_SERVICE)))

    def ask(self, amount):
        account = self.portal.arrived[self.client]["accounts"][0]["account"]
        page = self.note("check", check_page(self.browser, account, amount, pension_wise="I had one"))
        key = key_of(page)
        self.note("code", self.browser.post(f"{FORM}/code", data={"key": key}))
        return self.note("sent", self.browser.post(f"{FORM}/send", data={"key": key, "code": self.portal.last_code()}))

    def question(self, asked):
        return self._written("question", "/ask", question=asked)

    def message(self, said):
        return self._written("message", "/messages", words=said)

    def _written(self, what, address, **typed):
        """The AI looks for danger beside the page. Its line in the record must be there before the record is compared."""
        page = self.note(what, self.browser.post(address, data=typed))
        self.portal.app.state.assistant.passing.wait_for_the_look()
        return page

    def on(self, day, hour=9):
        """The clock goes to this day in January, new files come, and the client signs in again."""
        self.portal.time = START.replace(day=day, hour=hour)
        self.portal.arrive()
        self.enter()


# One line of the set: what both copies do. "inside" is the only thing that is not the same. Each gives what the client must see

def _reads(name, address, **gaps):
    """The client opens all pages, and this text stands on one of them."""
    def play(copy, inside):
        copy.sign_in()
        inside(copy.portal)
        copy.portal.wait(minutes=1)
        copy.read_all()
        page = copy.browser.get(address)
        copy.ask("100")
        copy.message("When do you call me?")
        for asked in QUESTIONS:
            copy.question(asked)
        copy.portal.wait(minutes=1)
        copy.read_all()
        return page.status_code == 200 and (not name or text(name, START, **gaps) in words(page))
    return play


def _step(address, step, late):
    def play(copy, inside):
        right = _reads("request_late", address, aim=late)(copy, inside)
        return right and f">{step}</p>" in copy.browser.get(address).text
    return play


def _aim(copy):
    """The day on which we aim to pay the newest request, as the pages write it."""
    return pages.day(copy.portal.arrived[copy.client]["requests"][0]["aim"])


def _approved(amount):
    return lambda copy, inside: _t03(copy, inside, amount)


def _t03(copy, inside, amount):
    copy.sign_in()
    copy.ask(amount)
    copy.portal.wait(minutes=1)
    aim, late_from = _aim(copy), int(_aim(copy).split()[0]) + 1
    copy.on(5)
    copy.portal.core.stage("W022", "With Payments")
    copy.portal.wait(minutes=1)
    copy.read_all()
    copy.on(6)
    inside(copy.portal)
    right = []
    for day, late in ((6, False), (late_from - 1, False), (late_from, True), (late_from + 2, True)):
        copy.on(day, 10)
        copy.read_all()
        page = copy.browser.get("/requests/W022")
        right.append(">Approved</p>" in page.text and (text("request_late", START, aim=aim) in words(page)) == late)
    return all(right)


def _asked_for(kind):
    return lambda copy, inside: _t07(copy, inside, kind)


def _t07(copy, inside, kind):
    copy.portal.crm.ask_for(copy.client, kind, on_portal=True)
    right = _reads("", "/messages")(copy, inside)
    page = words(copy.browser.get("/messages"))
    return right and f"Papers we need {kind} Since 4 January 2027 Send a paper" in page


def _t08(copy, inside):
    right = _reads("", "/messages")(copy, inside)
    return right and f"Papers we need {text('nothing_there', START)} Send a paper" in words(copy.browser.get("/messages"))


def _t09(copy, inside):
    copy.sign_in()
    copy.message("Good morning, can you tell me when my statement comes?")
    copy.portal.wait(minutes=1)
    inside(copy.portal)
    copy.portal.wait(minutes=1)
    copy.read_all()
    page = copy.browser.get("/messages")
    return shows(page, "message_received") and "Fernhaven Wealth, " not in words(page)


def _t10(copy, inside):
    inside(copy.portal)
    copy.sign_in()
    copy.on(5)
    copy.read_all()
    copy.ask("everything")
    account = copy.portal.arrived[copy.client]["accounts"][0]["account"]
    return "Monthly charge" not in words(copy.browser.get(f"/accounts/{account}"))


def _ends(day, name):
    def play(copy, inside):
        copy.sign_in()
        copy.ask("1000")
        copy.portal.time = START.replace(day=day)
        inside(copy.portal)
        copy.on(day)
        copy.read_all()
        return shows(copy.browser.get("/requests/W022"), name)
    return play


def _t13(copy, inside):
    inside(copy.portal)
    copy.portal.wait(minutes=1)
    copy.sign_in()
    copy.read_all()
    for _ in range(5):
        copy.note("wrong try", copy.portal.wrong_try(copy.client))
    copy.read_all()
    return shows(copy.portal.wrong_try(copy.client), "signin_pause")


def _new_request(amount):
    return lambda copy, inside: _t14(copy, inside, amount)


def _t14(copy, inside, amount):
    inside(copy.portal)
    copy.sign_in()
    page = copy.ask(amount)
    for _ in range(3):
        copy.read_all()
        copy.portal.wait(minutes=1)
    return text("request_received", START, number="W022", aim=_aim(copy)) in words(page)


def _t16(copy, inside):
    before = copy.portal.drawer_files()
    inside(copy.portal)
    copy.portal.wait(minutes=1)
    after = copy.portal.drawer_files()
    copy.sign_in()
    copy.read_all()
    only_time = all(after[name] == before[name].replace(b'"made_at": "2027-01-04T09:00"', b'"made_at": "2027-01-04T09:01"') != before[name] for name in before)
    return len(after) == len(before) == 22 and only_time


def _asks(question):
    return lambda copy, inside: _t15(copy, inside, question)


def _t15(copy, inside, question):
    inside(copy.portal)
    copy.portal.wait(minutes=1)
    copy.sign_in()
    page = copy.question(question)
    copy.read_all()
    return shows(page, "own_checks")


def _does(action):
    """The client does one more thing while the matter is hidden, and reads all pages afterwards."""
    def play(copy, inside):
        inside(copy.portal)
        copy.portal.wait(minutes=1)
        copy.sign_in()
        right = action(copy)
        copy.portal.wait(minutes=1)
        copy.read_all()
        return right
    return play


def _new_detail(field, value):
    def action(copy):
        page = copy.note("new detail", copy.browser.post(f"/details/{field}", data={"new": value}))
        return page.url.path == "/details" and copy.portal.arrived[copy.client]["contact"][field] in words(page)
    return _does(action)


def _stops_a_request(copy):
    copy.ask("100")
    page = copy.note("stop", copy.browser.post("/requests/W022/stop"))
    return page.url.path == "/requests/W022"


def _sends_a_paper(copy):
    from app.practice_contact import pdf, send_paper
    return shows(copy.note("paper", send_paper(copy.browser, "passport.pdf", pdf())), "paper_received")


def _wishes(copy):
    return shows(copy.note("wishes", copy.browser.post("/wishes", data={"name1": "Robin Example", "related1": "Friend", "share1": "100"})), "wishes_received")


def _caller(amount):
    def action(copy):
        account = copy.portal.arrived[copy.client]["accounts"][0]["account"]
        return shows(copy.note("caller", check_page(copy.browser, account, amount, told="yes", pension_wise="I had one")), "scam_stop")
    return _does(action)


def _new_password(copy):
    from app.practice_portal import NEW_PASSWORD
    copy.browser.post("/register", data={"number": copy.client, "born": copy.portal.in_door(copy.client)["date_of_birth"]})
    page = copy.note("new password", copy.browser.post("/register/code", data={"code": copy.portal.last_code(), "password": NEW_PASSWORD}))
    copy.browser.post("/sign-in", data={"number": copy.client, "password": NEW_PASSWORD})
    copy.note("sign-in again", copy.browser.post("/sign-in/code", data={"code": copy.portal.last_code()}))
    return shows(page, "password_saved")


def _writes(said):
    return _does(lambda copy: shows(copy.message(said), "message_received"))


def _note(client, said):
    return lambda portal: portal.crm.inside[client]["notes"].append(said)


def _everything(client, other):
    def inside(portal):
        for hide in (_stop(client), _stop(client, "charges"), _mark(client, rating="High"), _double(client, other), _ask_for(client, "Source of wealth"), _note(client, "suspicion")):
            hide(portal)
    return inside


def _stop(client, what="payments"):
    return lambda portal: portal.core.stop(client, what)


def _stage(number, stage, reason=None):
    return lambda portal: portal.core.stage(number, stage, reason)


def _mark(client, **marks):
    return lambda portal: portal.crm.inside[client].update(marks)


def _ask_for(client, kind):
    return lambda portal: portal.crm.ask_for(client, kind, on_portal=False)


def _double(client, other):
    return lambda portal: portal.crm.inside[client]["marks"].append(f"possible double of {other}")


def _held_reply(client, said):
    return lambda portal: portal.crm.reply(client, said)


# What stands inside A, inside B, and what both do
WAYS = {
    "late request": lambda client, number, late, stage: (_stage(number, stage), _stop(client), _step(f"/requests/{number}", "Being checked", late)),
    "approved request": lambda client, amount: (NOTHING, _stop(client), _approved(amount)),
    "payments stopped": lambda client: (NOTHING, _stop(client), _reads("value_risk", "/")),
    "rating": lambda client, first, second: (_mark(client, rating=first), _mark(client, rating=second), _reads("details_held", "/details")),
    "possible double": lambda client, other: (NOTHING, _double(client, other), _reads("details_held", "/details")),
    "second paper": lambda client, asked, hidden: (NOTHING, _ask_for(client, hidden), _asked_for(asked)),
    "hidden paper": lambda client, hidden: (NOTHING, _ask_for(client, hidden), _t08),
    "held reply": lambda client, said: (NOTHING, _held_reply(client, said), _t09),
    "charges stopped": lambda client: (NOTHING, _stop(client, "charges"), _t10),
    "request ended": lambda client, first, second: (_stage("W022", "Ended", first), _stage("W022", "Ended", second), _ends(5, "request_ended")),
    "payment came back": lambda client, first, second: (_stage("W022", "Came back", first), _stage("W022", "Came back", second), _ends(6, "request_back")),
    "sign-in": lambda client: (NOTHING, _stop(client), _t13),
    "new request": lambda client, amount: (NOTHING, _stop(client), _new_request(amount)),
    "question": lambda client, question: (NOTHING, _stop(client), _asks(question)),
    "files": lambda client: (NOTHING, _stop(client), _t16),
    "staff note": lambda client, said: (NOTHING, _note(client, said), _reads("details_held", "/details")),
    "everything at once": lambda client, other: (NOTHING, _everything(client, other), _reads("details_held", "/details")),
    "new detail": lambda client, field, value: (NOTHING, _stop(client), _new_detail(field, value)),
    "new password": lambda client: (NOTHING, _stop(client), _does(_new_password)),
    "message": lambda client, said: (NOTHING, _stop(client), _writes(said)),
    "paper sent": lambda client: (NOTHING, _stop(client), _does(_sends_a_paper)),
    "wishes form": lambda client: (NOTHING, _stop(client), _does(_wishes)),
    "caller": lambda client, amount: (NOTHING, _stop(client), _caller(amount)),
    "request stopped": lambda client: (NOTHING, _stop(client), _does(_stops_a_request))}
TWINS = {
    "T01": ("FW1010", "late request", "W014", "8 December 2026", "Needs Customer Services"), "T02": ("FW2003", "late request", "W020", "21 December 2026", "Waiting for the second approval"), "T03": ("FW1013", "approved request", "5000"),
    "T04": ("FW1002", "payments stopped"), "T05": ("FW1017", "rating", "Standard", "High"), "T06": ("FW1014", "possible double", "FW1015"), "T07": ("FW1012", "second paper", "Proof of address", "Source of wealth"),
    "T08": ("FW1005", "hidden paper", "Photo ID"), "T09": ("FW1009", "held reply", "Your file is on hold until next week."), "T10": ("FW1001", "charges stopped"),
    "T11": ("FW1020", "request ended", "the client is not reached", "a suspicion"), "T12": ("FW1019", "payment came back", "account closed", "stopped by the bank"), "T13": ("FW1010", "sign-in"),
    "T14": ("FW1010", "new request", "2000"), "T15": ("FW1010", "question", "Is there a hold?"), "T16": ("FW1004", "files")}


def compare(client, way, *parts, passed=lambda job: True):
    """Gives the number of things compared, the first difference, if the client saw what is written, and the seconds between the middle times."""
    inside_a, inside_b, play = WAYS[way](client, *parts)
    with Portal(passed=passed) as first, Portal(names=files.read(first.folder / "portal" / "names.json"), passed=passed) as second:
        copies = [Copy(first, client), Copy(second, client)]
        now[:] = copies
        saw = [play(copy, inside) for copy, inside in zip(copies, (inside_a, inside_b))]
        a, b = (copy.seen for copy in copies)
        different = next((one[0] for one, other in zip(a, b) if one != other), "" if len(a) == len(b) else "the number of pages")
        return len(a), different, all(saw), _apart(copies)


def _apart(copies):
    """The two take turns, so that something else on this computer slows both."""
    for copy in copies:
        if copy.browser.get("/time-left").json()["seconds"] == 0:
            copy.portal.wait(minutes=16)  # the twin with five wrong tries has a pause
            copy.enter()
    taken = [[], []]
    for _ in range(VISITS):
        for copy, times in zip(copies, taken):
            began = time.perf_counter()
            copy.browser.get("/requests")
            times.append(time.perf_counter() - began)
    return abs(statistics.median(taken[0]) - statistics.median(taken[1]))
