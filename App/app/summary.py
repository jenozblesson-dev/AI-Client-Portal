""""My summary": what the portal shows today about one client, as a PDF and as a spreadsheet. Both come from the same rows, made from the own drawer.

The files hold no time of their own making, so the same drawer gives the same file, byte for byte."""
import io
import re
import zipfile
from decimal import Decimal
from html import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from app.allowed import CHARGE, CHARGE_BACK
from app.pages import MADE_UP, day, number
from app.rules import text
from app.withdrawal import waits

PDF, SHEET = "application/pdf", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
GREEN = colors.HexColor("#1f5b3f")
NO_TIME = (1980, 1, 1, 0, 0, 0)
WIDTH = A4[0] - 40 * mm


def _parts(drawer):
    """[(heading, names of the columns, rows)]. An amount is a Decimal and everything else is a text."""
    accounts = [[one["account"], one["product"], one["option"] or "", *(Decimal(one[name]) for name in ("invested", "cash", "total")), day(one["price_day"])] for one in drawer["accounts"] if not waits(one)]
    before = [[one["account"], day(old["day"]), Decimal(old["total"])] for one in drawer["accounts"] for old in one["values"]]
    moved = sorted(drawer["movements"], key=lambda move: move["day"], reverse=True)
    charges = [move for move in moved if move["kind"].startswith((CHARGE, CHARGE_BACK))]
    return [("Accounts", ["Account", "Kind", "Option", "Invested", "Cash", "Total", "Price of"], accounts), ("Earlier values", ["Account", "Day", "Total"], before),
            ("Payments in and out", ["Day", "Account", "What", "Request", "Amount"], [[day(move["day"]), move["account"], move["kind"], move["request"] or "", Decimal(move["amount"])] for move in moved if move not in charges]),
            ("Charges", ["Day", "Account", "What", "Amount"], [[day(move["day"]), move["account"], move["kind"], Decimal(move["amount"])] for move in charges])]


def _head(drawer, today):
    return [f"{' and '.join(drawer['holders'])}, {drawer['client']}", day(today), text("summary_label", today), text("value_risk", today), MADE_UP]


def pdf(drawer, today):
    out, plain = io.BytesIO(), ParagraphStyle("plain", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=4)
    small, bold = ParagraphStyle("small", parent=plain, fontSize=8.5, leading=11, spaceAfter=0), ParagraphStyle("bold", parent=plain, fontName="Helvetica-Bold", fontSize=8.5, leading=11, spaceAfter=0)
    right = ParagraphStyle("right", parent=small, alignment=2)
    heading = ParagraphStyle("heading", parent=plain, fontName="Helvetica-Bold", fontSize=12, leading=16, spaceBefore=10, textColor=GREEN)
    story = [Paragraph("Fernhaven Wealth: my summary", ParagraphStyle("title", parent=heading, fontSize=16, leading=22)), *(Paragraph(escape(line), plain) for line in _head(drawer, today)), Spacer(1, 4)]
    for name, columns, rows in _parts(drawer):
        story.append(Paragraph(name, heading))
        if not rows:
            story.append(Paragraph(escape(text("nothing_there", today)), plain))
            continue
        cells = [[Paragraph(column, bold) for column in columns]] + [[Paragraph(number(f"{cell:.2f}"), right) if isinstance(cell, Decimal) else Paragraph(escape(cell), small) for cell in row] for row in rows]
        story.append(Table(cells, colWidths=[WIDTH / len(columns)] * len(columns), repeatRows=1, style=[("LINEBELOW", (0, 0), (-1, 0), 1, GREEN), ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                                                                                         ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    SimpleDocTemplate(out, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm, title="My summary", author="Fernhaven Wealth", lang="en-GB", invariant=1).build(story)
    return out.getvalue()


def spreadsheet(drawer, today):
    book, out = Workbook(), io.BytesIO()
    sheet = book.active
    sheet.title = "My summary"
    for line in ["Fernhaven Wealth: my summary", *_head(drawer, today)]:
        _row(sheet, [line])
    sheet["A1"].font = Font(bold=True, size=14)
    for name, columns, rows in _parts(drawer):
        _row(sheet, [])
        _row(sheet, [name], Font(bold=True, size=12))
        _row(sheet, [f"{column} (pounds)" if rows and isinstance(rows[0][place], Decimal) else column for place, column in enumerate(columns)] if rows else [text("nothing_there", today)], Font(bold=bool(rows)))
        for row in rows:
            _row(sheet, row)
    for column, width in zip("ABCDEFG", (22, 24, 26, 18, 18, 18, 18)):
        sheet.column_dimensions[column].width = width
    book.save(out)
    return _without_times(out.getvalue())


def _row(sheet, values, font=None):
    place = sheet.max_row + 1 if sheet.max_row > 1 or sheet["A1"].value else 1
    for column, value in enumerate(values or [""], 1):
        cell = sheet.cell(place, column, value)
        if isinstance(value, Decimal):
            cell.number_format, cell.alignment = "#,##0.00", Alignment(horizontal="right")
        else:
            cell.data_type = "s"  # a text that starts with = stays a text
        if font:
            cell.font = font


def _without_times(data):
    """The spreadsheet writes the time of saving into itself, in one of its files and beside each one."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            part = old.read(name)
            if name == "docProps/core.xml":
                part = re.sub(rb"<dcterms:(created|modified)[^>]*>.*?</dcterms:\1>", b"", part)
            new.writestr(zipfile.ZipInfo(name, NO_TIME), part, zipfile.ZIP_DEFLATED)
    return out.getvalue()


KINDS = {"pdf": ("PDF", PDF, pdf), "xlsx": ("Spreadsheet", SHEET, spreadsheet)}
