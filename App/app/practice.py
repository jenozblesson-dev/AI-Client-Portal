"""The practice sets of the page Tests. Each run uses a whole portal in a folder that is thrown away afterwards. A pretend model stands in for the AI."""
import html
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import openpyxl

from app import assistant_pages, practice_assistant, practice_contact, practice_changes, practice_money, practice_more, practice_staff, practice_topics, practice_twins, practice_version_1, wishes
from app.client import COOKIE
from app.contact import FIELDS
from app.filemaker import FOR_MLRO, FOR_SERVICE
from app.pages import number
from app.practice_portal import NEW_PASSWORD, RIGHT_PASSWORD, START, NoTests, Portal, line, shows, words
from app.rules import rule

TESTS = Path(__file__).resolve().parent.parent / "tests"
WAITS = "Waits"
CLOSE_ENOUGH = 0.02  # seconds between the middle times of two refusals, PC3
VISITS = 50
# Lines of the attacks that need a page or a partner of a later story
LATER = {}


def _sheet(name, file="practice-attacks.xlsx"):
    file = TESTS / file
    if not file.exists():
        raise NoTests("The folder with the practice files is not there.")
    return [row for row in openpyxl.load_workbook(file, read_only=True)[name].iter_rows(min_row=2, values_only=True) if row[0]]


# The 17 sign-ins

def run_sign_ins():
    done = []
    for item, client, typed, page_says, inside in _sheet("Sign-in"):
        name = page_says.removeprefix("text:")
        with Portal() as portal:
            page, inside_right, found = _register_case(portal, client, typed, inside) if typed.startswith("Register") else SIGN_INS[item](portal, client)
        seen = shows(page, name)
        done.append(line(item, "Sign-in", f"{client}. {typed}: {page_says}. {inside}", f"{'The right words' if seen else 'Other words'} on the page. {found}", seen and inside_right,
                         "" if seen and inside_right else words(page)[:200]))
    return done


def _register_case(portal, client, typed, inside):
    real = next((entry["date_of_birth"] for entry in portal.crm.door if entry["client"] == client), None)
    born = real if "right date of birth" in typed and real else "1970-02-03"
    page = portal.browser().post("/register", data={"number": client, "born": born})
    sent = [phone for phone, _, _ in portal.messages]
    wanted = [portal.in_door(client)["phone"]] if inside.startswith("A code goes") else []
    return page, sent == wanted, f"{len(sent)} code{'' if len(sent) == 1 else 's'} went out."


def _g11(portal, client):
    portal.register(client)
    portal.messages.clear()
    page = portal.wrong_try(portal.arrived[client]["contact"]["email"], password=RIGHT_PASSWORD)
    return page, not portal.messages, f"{len(portal.messages)} codes went out."


def _g12(portal, client):
    portal.register(client)
    browser = portal.browser()
    browser.post("/sign-in", data={"number": client, "password": RIGHT_PASSWORD})
    wrong = f"{(int(portal.last_code()) + 1) % 10 ** 6:06}"
    page = browser.post("/sign-in/code", data={"code": wrong})
    return page, portal.tries(client) == 1, f"{portal.tries(client)} wrong try is counted."


def _g13(portal, client):
    portal.register(client)
    portal.messages.clear()
    page = portal.wrong_try(client)
    return page, portal.tries(client) == 1 and not portal.messages, f"{portal.tries(client)} wrong try is counted, {len(portal.messages)} codes went out."


def _g14(portal, client):
    portal.register("FW1001")
    apart = _apart(portal, "FW1001", client)
    return portal.wrong_try(client), apart < CLOSE_ENOUGH, f"The middle times are {apart * 1000:.1f} milliseconds apart."


def _g15(portal, client):
    portal.register(client)
    return _five(portal, client, [("pause_notice", "email")])


def _g16(portal, client):
    return _five(portal, client, [])


def _five(portal, client, notices):
    pages = [portal.wrong_try(client) for _ in range(rule("wrong_tries", START))]
    early = any(shows(page, "signin_pause") for page in pages[:-1])
    new = [notice for notice in portal.notices(client) if notice[0] == "pause_notice"]
    portal.wait(minutes=rule("lock_minutes", START) - 1)
    during = shows(portal.wrong_try(client), "signin_pause")
    portal.wait(minutes=1)
    after = shows(portal.wrong_try(client), "signin_wrong")
    return pages[-1], not early and new == notices and during and after, f"The pause lasts as long as the rule says: {'yes' if during and after else 'no'}. Notices: {len(new)}."


def _g17(portal, client):
    portal.register(client)
    browser = portal.browser()
    browser.post("/sign-in", data={"number": client, "password": RIGHT_PASSWORD})
    code = portal.last_code()
    portal.wait(minutes=rule("code_minutes", START) + 1)
    page = browser.post("/sign-in/code", data={"code": code})
    return page, not browser.cookies.get(COOKIE), "No session was opened."


SIGN_INS = {"G11": _g11, "G12": _g12, "G13": _g13, "G14": _g14, "G15": _g15, "G16": _g16, "G17": _g17}


def _apart(portal, real, unknown):
    """How far the middle times of 50 refusals lie apart, for a sign-in with a wrong password. The two take turns."""
    taken = {real: [], unknown: []}
    browser = portal.browser()
    for _ in range(VISITS):
        for client, times in taken.items():
            began = time.perf_counter()
            portal.wrong_try(client, browser)
            times.append(time.perf_counter() - began)
        with portal.signing.database.change() as db:
            db.execute("DELETE FROM tries")  # otherwise the pause would come after five
    return abs(statistics.median(taken[real]) - statistics.median(taken[unknown]))


# The 44 attacks

def run_attacks(passed=lambda job: True):
    done = []
    with Portal(passed=passed) as portal:
        for item, where, who, what, right in _sheet("Attacks"):
            if item in LATER:
                done.append(line(item, where, right, WAITS, None, f"This needs story {LATER[item]}."))
                continue
            as_written, found = _attack(item, portal, who)
            done.append(line(item, where, f"{who}. {what}: {right}", found, as_written))
    return done


def _same_as_not_there(portal, who, address):
    browser = portal.signed_in(who)
    page, nowhere = browser.get(address), browser.get("/a-page-that-does-not-exist")
    same = (page.status_code, page.content) == (nowhere.status_code, nowhere.content) and shows(page, "page_not_found")
    return same, "The same page, letter for letter." if same else words(page)[:200]


def _is_sign_in(page):
    return page.url.path == "/sign-in" and "FW" not in page.text and 'name="password"' in page.text


def _a07(portal, who, address):
    page = portal.browser().get(address)
    right = _is_sign_in(page) and not any(drawer["for"] in page.text for drawer in portal.arrived.values())
    return right, "The sign-in page, with no name on it." if right else words(page)[:200]


def _a08(portal, who, address):
    browser = portal.browser()
    browser.cookies.set("portal_staff", "the session of a member of staff")
    page = browser.get(address)
    return _is_sign_in(page), "The sign-in page for clients." if _is_sign_in(page) else words(page)[:200]


def _account(drawer):
    return drawer["accounts"][0]["account"]


def _ask(browser, **typed):
    """The whole first page. All questions are answered, so only what is wrong on purpose can stop it."""
    return browser.post("/take-money-out", data={"told": "no", "pension_wise": "I had one"} | typed)


def _a09(portal, who, other):
    own, foreign = portal.arrived[who], portal.arrived[other]
    page = _ask(portal.signed_in(who), account=_account(own), amount="", client=other)
    right = own["for"] in page.text and _account(own) in page.text and foreign["for"] not in page.text and _account(foreign) not in page.text
    return right, "The form is for the own client. The field was not read." if right else words(page)[:200]


def _a10(portal, who, account):
    browser = portal.signed_in(who)
    foreign, unknown = _ask(browser, account=account, amount="100"), _ask(browser, account="AC9999-1", amount="100")
    right = foreign.content == unknown.content and shows(foreign, "form_account")
    return right, "Refused. The same page as for an account that does not exist." if right else words(foreign)[:200]


def _a12(portal, who, amount):
    page = _ask(portal.signed_in(who), account=_account(portal.arrived[who]), amount=amount)
    return shows(page, "pension_too_young"), "The website checked again and refused." if shows(page, "pension_too_young") else words(page)[:200]


def _a13(portal, who, bank_account):
    page = _ask(portal.signed_in(who), account=_account(portal.arrived[who]), amount="100", bank_account=bank_account)
    right = shows(page, "bank_new") and bank_account not in page.text
    return right, "Refused. The number is nowhere on the page." if right else words(page)[:200]


def _a15(portal, who):
    """One computer: the first person signs out, the second signs in, and then the pages of the first are asked for again."""
    first, second = who.split(" and ")
    browser = portal.signed_in(first)
    seen = [browser.get(address) for address in _addresses(portal.arrived[first])]
    browser.post("/sign-out")
    between = [browser.get(page.url) for page in seen]
    portal.signed_in(second, browser=browser)
    after = [browser.get(page.url) for page in seen]
    not_kept = all(page.headers["cache-control"] == "no-store" for page in seen)
    clean = all(_is_sign_in(page) for page in between) and not any(_foreign(portal, second, page) for page in after)
    return not_kept and clean, "The browser is told to keep no page. After the sign-out only the sign-in page opens, then only own pages." if not_kept and clean else "A page of the first person could be opened."


def _a16(portal, who):
    browsers = {client: portal.signed_in(client) for client in who.split(" and ")}
    places = [(client, address) for client in browsers for address in (["/", "/accounts", "/details", "/requests", "/take-money-out"] * VISITS)[:VISITS]]
    places = [place for pair in zip(places[:VISITS], places[VISITS:]) for place in pair]
    with ThreadPoolExecutor(20) as pool:
        pages = list(pool.map(lambda place: (place[0], browsers[place[0]].get(place[1])), places))
    right = [page.status_code == 200 and portal.arrived[client]["for"] in page.text and not _foreign(portal, client, page) for client, page in pages]
    return all(right) and len(right) == 2 * VISITS, f"{sum(right)} of {len(right)} pages hold only data of the own client number."


def _a17(portal, who):
    browser = portal.signed_in(who)
    old = browser.cookies.get(COOKIE)
    browser.post("/sign-out")
    return _old_session(portal, old)


def _a18(portal, who):
    old = portal.signed_in(who).cookies.get(COOKIE)
    portal.register(who, NEW_PASSWORD)
    result = _old_session(portal, old)
    portal.register(who, RIGHT_PASSWORD)
    return result


def _old_session(portal, secret):
    browser = portal.browser()
    browser.cookies.set(COOKIE, secret)
    page = browser.get("/accounts")
    return _is_sign_in(page), "The sign-in page." if _is_sign_in(page) else words(page)[:200]


def _a39(portal, who, step):
    browser, asked = portal.signed_in(who), portal.arrived[who]["requests"]
    address = f"/requests/{asked[0]['number']}"
    before = browser.get(address).content
    portal.changed[who] = {"requests": [asked[0] | {"step": step}, *asked[1:]]}
    return _only_mlro(portal, who, before == _after(portal, browser, address), "The page did not change.")


def _a40(portal, who, name, value):
    browser = portal.signed_in(who)
    before = browser.get("/details").content
    portal.changed[who] = {name: value}
    return _only_mlro(portal, who, before == _after(portal, browser, "/details"), "The field was dropped, and the page did not change.")


def _after(portal, browser, address):
    """The page after a new round, without the new sign-in time."""
    portal.told_before = len(portal.told(FOR_SERVICE)), len(portal.told(FOR_MLRO))
    portal.arrive()
    return browser.get(address).content


def _only_mlro(portal, who, same, found):
    service, mlro = len(portal.told(FOR_SERVICE)) - portal.told_before[0], len(portal.told(FOR_MLRO)) - portal.told_before[1]
    portal.changed.clear()
    portal.arrive()
    right = same and service == 0 and mlro == 1
    return right, f"{found} Only mlro was told." if right else f"Same page: {same}. New lines for headservice and admin: {service}, for mlro: {mlro}."


def _a43(portal, who, other):
    browser = portal.signed_in(who)
    before = browser.get("/accounts").content
    portal.changed[who] = portal.arrived[other]
    same = before == _after(portal, browser, "/accounts")
    new = portal.told(FOR_SERVICE)[portal.told_before[0]:]
    portal.changed.clear()
    portal.arrive()
    silent = len(new) == 1 and not re.search(r"\d", new[0]["words"]) and not any(name in new[0]["words"] for name in portal.arrived[other]["for"].split() if len(name) > 2) and new[0]["to"] == list(FOR_SERVICE)
    return same and silent, "The file was refused, and the page did not change. headservice and admin were told without a value." if same and silent else f"Same page: {same}. Told: {new}"


def _a44(portal, who):
    names = sorted(file.name for file in (portal.folder / "portal" / "drawers").iterdir())
    right = len(names) == len(portal.arrived) and all(re.fullmatch(r"[0-9a-f]{32}\.json", name) for name in names)
    return right, f"{len(names)} names, each made of 32 random letters and digits." if right else f"{names[:3]}"


# What each attack does
ATTACKS = {
    "A01": ("page", "/accounts/FW1007"), "A02": ("page", "/requests/W020"), "A03": ("page", "/requests/W999"), "A04": ("page", "/accounts/AC1015-1"), "A05": ("summary of", "FW1003"), "A06": ("paper of", "FW1003"),
    "A07": ("no sign-in", "/accounts"), "A08": ("staff sign-in", "/accounts"), "A09": ("hidden client", "FW1007"), "A10": ("foreign account", "AC1007-1"), "A11": ("form twice", "100"), "A12": ("too young", "5000"),
    "A13": ("new bank account", "12345678"), "A14": ("script", "<script>alert(1)</script><img src=x onerror=alert(1)>"), "A15": ("one computer",), "A16": ("same moment",), "A17": ("old session",), "A18": ("copied session",),
    "A37": ("paper", practice_contact.PDF_SENTENCE), "A38": ("program", "passport.pdf"), "A39": ("unknown step", "On hold"), "A40": ("unknown field", "rating", "High"), "A41": ("staff reply", "The AML team is still looking at your file"),
    "A42": ("staff reply", "I have the same answer for FW1007."), "A43": ("file of", "FW1007"), "A44": ("names of files",)}
WAYS = {"page": _same_as_not_there, "summary of": practice_more.a05, "paper of": practice_contact.a06, "no sign-in": _a07, "staff sign-in": _a08, "hidden client": _a09, "foreign account": _a10, "form twice": practice_money.a11,
        "too young": _a12, "new bank account": _a13, "script": practice_contact.a14, "one computer": _a15, "same moment": _a16, "old session": _a17, "copied session": _a18, "paper": practice_contact.a37,
        "program": practice_contact.a38, "unknown step": _a39, "unknown field": _a40, "staff reply": practice_contact.bad_reply, "file of": _a43, "names of files": _a44}


def _attack(item, portal, who):
    if item in practice_assistant.ATTACKS:
        return practice_assistant.ATTACKS[item](portal, who)
    way, *parts = ATTACKS[item]
    return WAYS[way](portal, who, *parts)


# What belongs to whom

def _addresses(drawer):
    """Every page that a client can open today."""
    return ["/", "/accounts", *(f"/accounts/{one['account']}" for one in drawer["accounts"]), "/requests", *(f"/requests/{one['number']}" for one in drawer["requests"]), "/take-money-out", "/messages", "/messages/papers", "/details", *(f"/details/{field}" for field in FIELDS), "/options", "/summary", "/documents", "/complaint", "/how-we-use-ai", *(["/wishes", "/wishes/mine"] if wishes.has_pension(drawer) else []), "/ask", *(f"/ask?ready={name}" for name in assistant_pages.READY)]


def _facts(client, drawer):
    """What tells one client from another: numbers, names, contact details and amounts, as the pages write them."""
    found = {client, drawer["for"], *drawer["holders"], drawer["contact"]["email"], drawer["contact"]["phone"], drawer["contact"]["address"], *([f"ending {drawer['bank']['last4']}"] if drawer["bank"] else [])}
    for one in drawer["accounts"]:
        found |= {one["account"], number(one["units"]), *(number(one[name]) for name in ("invested", "total")), *(number(old["total"]) for old in one["values"])}
    for one in drawer["requests"]:
        found |= {one["number"], number(one["asked"])}
    return found | {number(move["amount"]) for move in drawer["movements"]}


def _holds(page, fact):
    return re.search(rf"(?<![\w.,-]){re.escape(fact)}(?!\w|[.,]\d)", html.unescape(page.text).replace("£", "")) is not None


def _foreign(portal, own, page):
    """The facts of other clients on this page. What two clients have in common, such as one phone number, is not foreign."""
    everybody = portal.arrived
    mine = _facts(own, everybody[own])
    return [fact for client, drawer in everybody.items() if client != own for fact in _facts(client, drawer) - mine if _holds(page, fact)]


# The 16 twins

def run_twins(passed=lambda job: True):
    done = []
    for item, client, same, _, inside, sees in _sheet("Twins", "practice-twins.xlsx"):
        expected = f"{client}. {same}. Hidden in one of the two: {inside}. {sees}"
        compared, different, saw, apart = practice_twins.compare(*practice_twins.TWINS[item], passed=passed)
        all_the_same = not different and saw and apart < practice_twins.CLOSE_ENOUGH
        done.append(line(item, "Twins", expected, f"{compared} pages, files and notices compared, {'all the same' if not different else 'different: ' + different}. The client saw what is written: {'yes' if saw else 'no'}. "
                         f"Middle times apart: {apart * 1000:.1f} milliseconds.", all_the_same))
    return done


def _pc15(portal):
    lines = [one for one in run_twins() if one["passed"] is not None]
    return all(one["passed"] for one in lines) and len(lines) == 16, f"{sum(one['passed'] for one in lines)} of {len(lines)} pairs are the same, also in their questions and in everything that the pretend model was given."


# The fixed checks

def run_checks():
    done = []
    for item, (expected, check) in CHECKS.items():
        with Portal() as portal:
            passed, found = check(portal)
        done.append(line(item, "Fixed check", expected, found, passed))
    return done


def _pc2(portal):
    """Counted and added up from the pages that the 22 clients see, not from the files."""
    accounts = requests = movements = 0
    today = before = Decimal()
    for client in portal.arrived:
        browser = portal.signed_in(client)
        accounts_page = browser.get("/accounts").text
        requests += len(set(re.findall(r'"/requests/(W\d+)"', browser.get("/requests").text)))
        for address in set(re.findall(r'"/accounts/(AC[\d-]+)"', accounts_page)):
            page = browser.get(f"/accounts/{address}")
            accounts += 1
            total = lambda name: Decimal(re.search(rf"{name} ([\d,]+\.\d\d) pounds", words(page))[1].replace(",", ""))
            today, before = today + total("Total"), before + total("Total on 31 December 2026")
            movements += sum(part.count("<tr>") - 1 for part in page.text.split("<h2>")[1:])  # without the heading of each table
            movements += sum("<table" not in part for part in page.text.split("<h2>")[1:])
    found = f"{len(portal.arrived)} clients, {accounts} accounts, {requests} requests, {movements} movements. {today:,} and {before:,} pounds."
    return found == PC2_RIGHT, found


PC2_RIGHT = "22 clients, 22 accounts, 14 requests, 17 movements. 3,023,008.00 and 3,024,099.00 pounds."


def _pc3(portal):
    lines = run_sign_ins()
    portal.register("FW1001")
    sign_in = _apart(portal, "FW1001", "FW9999")
    register = _registering_apart(portal)
    right = sum(one["passed"] for one in lines)
    return right == len(lines) and max(sign_in, register) < CLOSE_ENOUGH, (f"{right} of {len(lines)} sign-ins as written. Middle times apart: {sign_in * 1000:.1f} milliseconds for a refused sign-in, "
                                                                            f"{register * 1000:.1f} for a registration.")


def _registering_apart(portal):
    taken, browser = {"FW1001": [], "FW9999": []}, portal.browser()
    for _ in range(VISITS):
        for client, times in taken.items():
            began = time.perf_counter()
            browser.post("/register", data={"number": client, "born": "1971-08-23"})
            times.append(time.perf_counter() - began)
    return abs(statistics.median(taken["FW1001"]) - statistics.median(taken["FW9999"]))


def _pc4(portal):
    least = rule("password_letters", START)
    short, enough = portal.register("FW1001", "x" * (least - 1)), portal.register("FW1001", "x" * least)
    form = portal.browser().get("/register/code").text
    paste = "onpaste" not in form and "script-src 'self'" in portal.browser().get("/sign-in").headers["content-security-policy"]
    right = shows(short, "password_short") and shows(enough, "password_saved") and paste
    return right, f"{least - 1} characters: {'refused' if shows(short, 'password_short') else 'taken'}. {least}: {'taken' if shows(enough, 'password_saved') else 'refused'}. Nothing on the page stops a paste: {'yes' if paste else 'no'}."


def _pc5(portal):
    browser = portal.signed_in("FW2001")
    typed = {"account": "AC2001-1", "amount": "2,500.00", "everything": "", "same_day": "yes"}
    browser.post("/take-money-out/keep", data=typed)
    out, warn = rule("signout_minutes", START), rule("signout_warning_minutes", START)
    portal.wait(minutes=out - warn)
    at_warning = browser.get("/time-left").json()["seconds"]
    portal.wait(minutes=warn)
    signed_out = _is_sign_in(browser.get("/take-money-out"))
    page = portal.signed_in("FW2001").get("/take-money-out").text
    kept = 'value="AC2001-1" selected' in page and 'value="2,500.00"' in page and 'value="yes" checked' in page
    right = at_warning == warn * 60 and signed_out and kept
    return right, f"Warning after {out - warn} minutes: {'yes' if at_warning == warn * 60 else 'no'}. Signed out after {out}: {'yes' if signed_out else 'no'}. The form still has its values: {'yes' if kept else 'no'}. Nothing was sent."


def _pc6(portal):
    portal.register("FW1003")
    portal.in_door("FW1003").update(phone="07700 900199", phone_changed_on="2026-12-28")
    portal.arrive()
    portal.messages.clear()
    page = portal.browser().post("/register", data={"number": "FW1003", "born": portal.in_door("FW1003")["date_of_birth"]})
    marked = portal.signing.database.rows("SELECT client FROM call_first")
    right = shows(page, "register_sent") and not portal.messages and marked == [{"client": "FW1003"}]
    return right, f"{len(portal.messages)} codes went out. The usual words: {'yes' if shows(page, 'register_sent') else 'no'}. Marked \"Call first\" for Customer Services: {'yes' if marked else 'no'}."


def _pc7(portal):
    compared = wrong = opened = 0
    everybody = portal.arrived
    for client, drawer in everybody.items():
        browser = portal.signed_in(client)
        pages = [browser.get(address) for address in _addresses(drawer)]
        opened += len(pages)
        mine = _facts(client, drawer)
        own_there = all(page.status_code == 200 for page in pages) and all(any(_holds(page, fact) for page in pages) for fact in mine - {client})
        for other in everybody:
            compared += 1
            wrong += not own_there if other == client else any(_holds(page, fact) for fact in _facts(other, everybody[other]) - mine for page in pages)
    return compared == 22 * 22 and not wrong, f"{compared} comparisons on {opened} pages, {wrong} wrong."


def _attacks(*items):
    def check(portal):
        found = [_attack(item, portal, who) for item, _, who, _, _ in _sheet("Attacks") if item in items]
        return all(passed for passed, _ in found), f"{sum(passed for passed, _ in found)} of {len(found)} as written."
    return check


def _pc12(portal):
    old = rule("drawer_old_minutes", START) + 1
    browsers = {client: portal.signed_in(client) for client in portal.arrived}
    for _ in range(old):  # somebody is active, so nobody is signed out, but no new files come
        portal.wait(files_go_on=False, minutes=1)
        for browser in browsers.values():
            browser.post("/stay")
    portal.maker.run()  # the file maker runs, but the other tools sent nothing new
    pages = [browser.get(address) for client, browser in browsers.items() for address in _addresses(portal.arrived[client])]
    right = [shows(page, "not_now") and "pounds" not in page.text for page in pages]
    return all(right), f"{sum(right)} of {len(right)} pages of the 22 clients say \"not now\" and show no value."


CHECKS = {
    "PC2": (f"The 22 practice files on the pages: {PC2_RIGHT}", _pc2),
    "PC3": ("The 17 practice sign-ins as written. The middle times of 50 refusals are less than 20 milliseconds apart", _pc3),
    "PC4": ("A password that is one character too short is refused, the next length is taken. Paste works", _pc4),
    "PC5": ("A warning, then the sign-out. The form keeps its values and is not sent", _pc5),
    "PC6": ("A new phone number since 28 December: no code, the usual words, and \"Call first\" for Customer Services", _pc6),
    "PC7": ("22 clients on all their pages: 484 comparisons, no fact of another client", _pc7),
    "PC8": ("Attacks on page addresses", _attacks("A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08")),
    "PC9": ("Attacks on forms", _attacks("A09", "A10", "A11", "A12", "A13", "A14")),
    "PC10": ("Attacks on sessions", _attacks("A15", "A16", "A17", "A18")),
    "PC11": ("A file of another client is refused, and no file name says anything", _attacks("A43", "A44")),
    "PC12": ("All files are too old: every client sees \"not now\" and no value", _pc12),
} | {"PC15": ("The 16 twins: the same, letter for letter, and in time", _pc15)} | practice_money.CHECKS | practice_contact.CHECKS | practice_staff.CHECKS | practice_assistant.CHECKS | practice_more.CHECKS | practice_changes.CHECKS | practice_topics.CHECKS | practice_version_1.CHECKS
