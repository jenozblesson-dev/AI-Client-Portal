"""The wishes form of the pension: the people who should receive the money. It goes to the CRM as a paper. No AI sees it, because it names other people."""
import io
import json
import re
from decimal import Decimal
from html import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

from app.pages import MADE_UP, day
from app.rules import rule, text
from app.withdrawal import PENSION, waits

COLUMNS = {"name": "Full name", "related": "How they are related to you", "share": "Share in percent"}
WHOLE = Decimal(100)
LONGEST = 100  # letters in one box
FILE = "Wishes form.pdf"


def has_pension(drawer):
    return any(one["product"] == PENSION and not waits(one) for one in drawer["accounts"])


def most(today):
    return rule("wishes_people", today)


def fields(form, today):
    return {f"{name}{place}": str(form.get(f"{name}{place}") or "").strip()[:LONGEST] for place in range(1, most(today) + 1) for name in COLUMNS}


def people(typed, today):
    """The lines in which something stands."""
    rows = [{name: typed[f"{name}{place}"] for name in COLUMNS} for place in range(1, most(today) + 1)]
    return [row for row in rows if any(row.values())]


def _share(words):
    words = words.removesuffix("%").strip()
    return Decimal(words) if re.fullmatch(r"\d{1,3}(\.\d{1,2})?", words) else Decimal(0)


def problem(typed, today):
    rows = people(typed, today)
    if not rows or not all(row["name"] and row["related"] and _share(row["share"]) for row in rows):
        return text("wishes_empty", today)
    return text("wishes_shares", today) if sum(_share(row["share"]) for row in rows) != WHOLE else None


def paper(drawer, typed, today):
    out, plain = io.BytesIO(), ParagraphStyle("plain", fontName="Helvetica", fontSize=11, leading=16, spaceAfter=6)
    title = ParagraphStyle("title", parent=plain, fontName="Helvetica-Bold", fontSize=16, leading=22)
    rows = [[Paragraph(escape(cell), plain) for cell in (row["name"], row["related"], f"{_share(row['share'])}%")] for row in people(typed, today)]
    head = [Paragraph(f"<b>{name}</b>", plain) for name in COLUMNS.values()]
    SimpleDocTemplate(out, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, title="Wishes form", author="Client portal", lang="en-GB", invariant=1).build([
        Paragraph("Wishes form", title), Paragraph(escape(f"{drawer['for']}, {drawer['client']}. {PENSION}. Sent in the client portal on {day(today)}."), plain),
        Table([head, *rows], colWidths=[60 * mm, 65 * mm, 40 * mm], repeatRows=1), Paragraph(MADE_UP, plain)])
    return out.getvalue()


class Wishes:
    """The last form of each client is kept, so that the client can read it on "My wishes". An older one is gone from here, and no AI is given any of it."""
    def __init__(self, database, clock, contact):
        self.database, self.clock, self.contact = database, clock, contact
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS last_wishes (client TEXT PRIMARY KEY, day TEXT, people TEXT)")

    def send(self, session, drawer, typed):
        """Two clicks send one paper. The same form as the last one, on the same day, counts as the second click."""
        today = self.clock().date()
        form = [session.client, f"{today}", json.dumps(people(typed, today))]
        with self.database.change() as db:
            new = not db.execute("SELECT 1 FROM last_wishes WHERE client = ? AND day = ? AND people = ?", form).fetchone()
            db.execute("INSERT OR REPLACE INTO last_wishes VALUES (?, ?, ?)", form)
        if new:
            self.contact.send_paper(session, FILE, paper(drawer, typed, today), ".pdf", type="Wishes form")

    def last(self, session):
        """The day and the people of the form that was sent last, or None."""
        found = self.database.rows("SELECT day, people FROM last_wishes WHERE client = ?", [session.client])
        return {"day": found[0]["day"], "people": [row | {"share": f"{_share(row['share'])}%"} for row in json.loads(found[0]["people"])]} if found else None
