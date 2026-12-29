"""The company's one application form, filled in. It is drawn by the same code as Shared/application-form.pdf (the CRM's tests/making/form.py), so "New clients" reads
a form from the portal in the same way as one that came by post. One thing is new: the box "Signature" says that a code on the phone was the signature."""
import io

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

GREEN, SOFT, LINE, INK = HexColor("#1f5b3f"), HexColor("#55635b"), HexColor("#7b8a81"), HexColor("#17211c")
WIDE, TALL = A4
LEFT, RIGHT = 42, WIDE - 42
PEOPLE_ON_A_PAGE = 4
SIGNED = "Signed with a phone code"


class Form:
    def __init__(self, file, answers):
        self.answers = answers
        self.page = Canvas(file, pagesize=A4, invariant=1)
        self.page.setTitle("Fernhaven Wealth: application form")
        self.number = 0
        self.first_page()
        self.people_page()
        self.last_page()
        self.page.save()

    # The parts that every page uses

    def start(self):
        self.number += 1
        page = self.page
        page.setFillColor(GREEN)
        page.setFont("Helvetica-Bold", 17)
        page.drawString(LEFT, TALL - 48, "Fernhaven Wealth")
        page.setFont("Helvetica", 12)
        page.drawRightString(RIGHT, TALL - 48, f"Application form, page {self.number} of 3")
        page.setStrokeColor(GREEN)
        page.setLineWidth(2)
        page.line(LEFT, TALL - 56, RIGHT, TALL - 56)
        self.y = TALL - 76

    def finish(self):
        self.page.setFillColor(SOFT)
        self.page.setFont("Helvetica", 7.5)
        self.page.drawString(LEFT, 26, "Fernhaven Wealth is a made-up company, created for a personal project. Do not fill in real details.")
        self.page.showPage()

    def heading(self, text, help_text=""):
        self.page.setFillColor(GREEN)
        self.page.setFont("Helvetica-Bold", 11.5)
        self.page.drawString(LEFT, self.y, text)
        if help_text:
            self.page.setFillColor(SOFT)
            self.page.setFont("Helvetica", 8.5)
            self.page.drawString(LEFT, self.y - 12, help_text)
            self.y -= 12
        self.y -= 18

    def write(self, x, y, text, wide, size=10.5):
        self.page.setFillColor(INK)
        font = "Helvetica"
        while self.page.stringWidth(text, font, size) > wide and size > 6:
            size -= 0.5
        self.page.setFont(font, size)
        self.page.drawString(x, y, text)

    def box(self, x, wide, label, key_or_text, tall=20, lines=1):
        text = self.answers.get(key_or_text) or ""
        self.box_with(x, wide, label, text, tall, lines)

    def box_with(self, x, wide, label, text, tall=20, lines=1):
        text = text or ""
        page = self.page
        page.setFillColor(SOFT)
        page.setFont("Helvetica", 8)
        page.drawString(x, self.y, label)
        page.setStrokeColor(LINE)
        page.setLineWidth(0.7)
        page.rect(x, self.y - 4 - tall, wide, tall)
        font, size = "Helvetica", 10.5
        wrapped = simpleSplit(str(text), font, size, wide - 12) if lines > 1 else [str(text)]
        for number, line in enumerate(wrapped):
            if line:
                self.write(x + 6, self.y - 4 - 14 - number * 15, line, wide - 12)

    def choices(self, key, options, gap):
        """Square boxes. The chosen one holds an X, and all others stay empty."""
        x = LEFT
        for option in options:
            self.tick(x, option, self.answers.get(key) == option)
            x += gap if isinstance(gap, (int, float)) else gap.pop(0)
        self.y -= 22

    def tick(self, x, words, chosen):
        page = self.page
        page.setStrokeColor(LINE)
        page.setLineWidth(0.9)
        page.rect(x, self.y - 3, 11, 11)
        if chosen:
            page.setFillColor(INK)
            page.setFont("Helvetica-Bold", 11)
            page.drawString(x + 1.8, self.y - 1.4, "X")
        page.setFillColor(INK)
        page.setFont("Helvetica", 10)
        page.drawString(x + 17, self.y, words)

    # The three pages

    def first_page(self):
        self.start()
        self.heading("1. Who is applying?", "Put an X in one box.")
        self.choices("client_type", ["Individual", "Joint clients", "Company", "Trust"], 125)
        third = (RIGHT - LEFT - 14) / 3
        self.box(LEFT, third * 2, "Name of the company or trust (leave empty for people)", "name")
        self.box(LEFT + third * 2 + 14, third, "Country where the company or trust is based", "country")
        self.y -= 46
        self.heading("2. Which product?", "Joint clients, companies and trusts can choose the Investment Account only.")
        self.choices("product", ["Personal Pension", "Stocks and Shares ISA", "Investment Account"], 170)
        self.heading("Investment option", "For all three products.")
        self.choices("option", ["Steady", "Balanced", "Growth"], 125)
        self.y -= 6
        self.heading("3. Your money")
        self.page.setFillColor(SOFT)
        self.page.setFont("Helvetica", 8)
        self.page.drawString(LEFT, self.y, "First payment")
        self.y -= 14
        self.choices("first_kind", ["One single payment", "Monthly payment", "Transfer from another provider"], 160)
        half = (RIGHT - LEFT - 14) / 2
        self.box(LEFT, half, "Amount of the first payment (pounds)", "first_amount")
        self.box(LEFT + half + 14, half, "Total amount you plan to invest (pounds)", "amount")
        self.y -= 40
        self.box(LEFT, RIGHT - LEFT, "Where does the money come from? Please use your own words.", "money_from", tall=52, lines=3)
        self.y -= 78
        self.heading("4. How can we reach you?", "Joint clients, companies and trusts: name one of the people in part 6 as the main contact. All messages go to this person.")
        self.box(LEFT, half, "Name of the main contact", "main_contact")
        self.box(LEFT + half + 14, half, "Phone number", "phone")
        self.y -= 40
        self.box(LEFT, half, "Email address", "email")
        self.box(LEFT + half + 14, half, "Address for letters", "letters_to")
        self.y -= 44
        self.page.setFillColor(SOFT)
        self.page.setFont("Helvetica", 8)
        self.page.drawString(LEFT, self.y, "How do you want us to contact you?")
        self.y -= 14
        self.choices("prefers", ["Email", "Phone", "Letter"], 125)
        self.y -= 8
        self.heading("5. How did you apply?")
        self.choices("how_met", ["I met a Fernhaven adviser in person", "I applied by post or online"], 250)
        self.finish()

    def people_page(self):
        self.start()
        self.heading("6. The people", "Every client, director, owner, settlor, trustee and beneficiary. Use a second copy of this page for more than 4.")
        people = self.answers.get("people") or []
        third = (RIGHT - LEFT - 28) / 3
        for number in range(PEOPLE_ON_A_PAGE):
            person = people[number] if number < len(people) else {}
            self.page.setFillColor(INK)
            self.page.setFont("Helvetica-Bold", 10)
            self.page.drawString(LEFT, self.y - 2, f"Person {number + 1}")
            self.y -= 18
            self.box_with(LEFT, third * 2 + 14, "Full name", person.get("full_name", ""))
            self.box_with(LEFT + 2 * (third + 14), third, "Date of birth", person.get("date_of_birth", ""))
            self.y -= 37
            self.box_with(LEFT, third * 2 + 14, "Home address with postcode", person.get("address", ""))
            self.box_with(LEFT + 2 * (third + 14), third, "Country where you live", person.get("country", ""))
            self.y -= 37
            quarter = (RIGHT - LEFT - 42) / 4
            for place, (label, key) in enumerate([("Nationality", "nationality"), ("Job", "job"), ("Role, such as trustee", "role"), ("Share owned (%)", "share_owned")]):
                self.box_with(LEFT + place * (quarter + 14), quarter, label, person.get(key, ""))
            self.y -= 46
        self.finish()

    def last_page(self):
        self.start()
        half = (RIGHT - LEFT - 14) / 2
        self.heading("7. Pension and ISA only")
        self.box(LEFT, half, "National Insurance number", "ni_number")
        self.y -= 46
        self.tick(LEFT, "I do not have a National Insurance number.", self.answers.get("no_ni_number"))
        self.y -= 30
        self.heading("8. ISA only")
        self.box(LEFT, half, "Tax year of this application", "tax_year")
        self.y -= 42
        for words in ("I am 18 or over.", "I live in the United Kingdom for tax purposes.",
                      "I will stay within the yearly limit of 20,000 pounds across all my ISAs."):
            self.tick(LEFT, words, self.answers.get("isa_declaration"))
            self.y -= 20
        self.y -= 10
        self.heading("9. Company only")
        self.tick(LEFT, "We are a regulated financial firm.", self.answers.get("regulated"))
        self.y -= 20
        self.tick(LEFT, "We invest our own money.", self.answers.get("own_money"))
        self.y -= 34
        self.heading("10. Signature", "Every client, director or trustee who applies signs here. The details in this form are correct.")
        third = (RIGHT - LEFT - 28) / 3
        signed = self.answers.get("signed") or []
        for number in range(PEOPLE_ON_A_PAGE):
            name, day = signed[number] if number < len(signed) else ("", "")
            self.box_with(LEFT, third, "Name", name, tall=26)
            self.box_with(LEFT + third + 14, third, "Signature", SIGNED if name else "", tall=26)
            self.box_with(LEFT + 2 * (third + 14), third, "Date", day, tall=26)
            self.y -= 46
        self.finish()


def drawn(answers):
    """The PDF as bytes."""
    out = io.BytesIO()
    Form(out, answers)
    return out.getvalue()


def can_show(words):
    """The letters of the form are those of Western Europe. It would show a black box for any other."""
    try:
        words.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False
