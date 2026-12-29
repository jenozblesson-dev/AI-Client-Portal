"""The fixed checks: the summary, the wishes form and the three options. The checks with a real browser are in code-tests/test_look.py."""
import html
import io
import re

import openpyxl
from pypdf import PdfReader

from app.practice_money import yes
from app.practice_portal import START, shows
from app.rules import text


def summary_links(page):
    return re.findall(r'href="(/summary/[^"]+)"', page.text)


def pdf_words(data):
    return re.sub(r"\s+", " ", " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages))


def sheet_cells(data):
    return [value for row in openpyxl.load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True) for value in row if value is not None]


def a05(portal, who, other):
    """The link is right, only the client is another one. It also ends with the visit."""
    owner, browser = portal.signed_in(other), portal.signed_in(who)
    links = summary_links(owner.get("/summary"))
    nowhere = browser.get("/a-page-that-does-not-exist")
    same = all((page.status_code, page.content) == (404, nowhere.content) for page in map(browser.get, links))
    opens = all(owner.get(link).status_code == 200 for link in links)
    owner.post("/sign-out")
    ended = all(portal.signed_in(other, browser=owner).get(link).status_code == 404 for link in links)
    right = same and opens and ended and len(links) == 2
    return right, "The same page, letter for letter. The link works only for its owner, and only in the same visit." if right else f"Same page: {same}. Opens for the owner: {opens}. Ended: {ended}."


def _pc47(portal):
    links = summary_links((browser := portal.signed_in("FW1018")).get("/summary"))
    files = {link.rpartition(".")[2]: browser.get(link).content for link in links}
    pdf, cells = pdf_words(files["pdf"]), sheet_cells(files["xlsx"])
    label = text("summary_label", START)
    in_pdf = all(value in pdf for value in ("119,520.00", "3,100.00", "122,620.00", "W011", "8,900.00", label))
    in_sheet = {119520, 3100, 122620, "W011", label} <= set(cells) and -8900 in cells
    empty = pdf_words(browser_file(portal, "FW1017", "pdf"))
    return in_pdf and in_sheet and label in empty, f"The PDF has the four amounts, W011 and the label: {yes(in_pdf)}. The spreadsheet too, as numbers: {yes(in_sheet)}. A client without a charge gets a summary as well: {yes(label in empty)}."


def browser_file(portal, client, kind):
    browser = portal.signed_in(client)
    return browser.get(next(link for link in summary_links(browser.get("/summary")) if link.endswith(kind))).content


PEOPLE = {"name1": "Rowan Ashdown", "related1": "Daughter", "name2": "Ellis Ashdown", "related2": "Son"}


def _pc48(portal):
    browser = portal.signed_in("FW1001")
    portal.model.given.clear()
    first = browser.post("/wishes", data=PEOPLE | {"share1": "60", "share2": "30"})
    portal.wait(minutes=1)
    refused = shows(first, "wishes_shares") and not portal.crm.papers and 'value="Rowan Ashdown"' in first.text
    pages = [browser.post("/wishes", data=PEOPLE | {"share1": "60", "share2": "40"}) for _ in range(2)]
    portal.wait(minutes=1)
    papers = [one for one in portal.crm.papers if one["client"] == "FW1001"]
    received = all(shows(page, "wishes_received") for page in pages) and len(papers) == 1 and (papers[0]["name"], papers[0]["type"]) == ("Wishes form.pdf", "Wishes form") and not portal.crm.read_by_ai
    said = pdf_words((portal.crm.folder / "incoming" / papers[0]["file"]).read_bytes()) if papers else ""
    whole = all(part in said for part in ("Rowan Ashdown", "Daughter", "60%", "Ellis Ashdown", "40%", "FW1001"))
    none = not portal.model.given
    no_pension = portal.signed_in("FW1002").get("/wishes").status_code == 404
    return refused and received and whole and none and no_pension, (f"60 and 30: refused, and nothing was sent: {yes(refused)}. 60 and 40, clicked twice: received, and the CRM has one paper: {yes(received)}, with both people and shares: {yes(whole)}. "
                                                                    f"Given to the pretend model: {len(portal.model.given)}. Without a pension there is no such page: {yes(no_pension)}.")


def _pc49(portal):
    pages, marks = [], []
    for client in ("FW1002", "FW1001"):
        main = re.search(r"<main.*</main>", portal.signed_in(client).get("/options").text, re.S)[0]
        marks.append(re.findall(r"(\w+) \(yours\)", main))
        pages.append(main.replace(" (yours)", ""))
    own = [[one["option"] for one in portal.arrived[client]["accounts"]] for client in ("FW1002", "FW1001")]
    said = html.unescape(pages[0])
    order = re.findall(r"<td[^>]*>(Steady|Balanced|Growth)</td>", said) == ["Steady", "Balanced", "Growth"]
    risk = f"<p>{text('value_risk', START)}</p>" in said and "<form" not in said and all(share in said for share in ("About 30%", "About 60%", "About 90%"))
    return pages[0] == pages[1] and marks == own and order and risk, (f"The same page apart from the mark: {yes(pages[0] == pages[1])}. The mark stands at the own option: {yes(marks == own)}. Steady, Balanced, Growth: {yes(order)}. "
                                                                    f"The sentence about risk is a paragraph like all others, and the page has no button: {yes(risk)}. The size of the letters is measured in a real browser.")


CHECKS = {
    "PC47": ("FW1018 downloads \"My summary\" as PDF and spreadsheet: the numbers of the page, and the label", _pc47),
    "PC48": ("The wishes form with shares of 60 and 30, then 60 and 40: refused, then received. The AI is given nothing of it", _pc48),
    "PC49": ("\"Compare the options\" for two clients: the same page, apart from the mark at the own option", _pc49),
}
