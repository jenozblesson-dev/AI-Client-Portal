"""Looks if a line stands in a company document, word for word. Only the door for changes needs it: a new version of a document must still hold every line that a rule
or a client fact names. The client website never opens a company document."""
import re
import zipfile
from xml.etree import ElementTree

import openpyxl
from pypdf import PdfReader

from app.rules import DATA

LIBRARY = DATA.parent.parent / "Shared" / "Library"
ENDINGS = (".docx", ".xlsx", ".pdf")
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _words_in(part):
    return "".join(words.text or "" for words in part.iter(f"{WORD}t"))


def _docx(file):
    """Each paragraph, and each row of a table once more with a line between its cells."""
    with zipfile.ZipFile(file) as parts:
        root = ElementTree.fromstring(parts.read("word/document.xml"))
    return [_words_in(one) for one in root.iter(f"{WORD}p")] + [" | ".join(_words_in(cell) for cell in row.iter(f"{WORD}tc")) for row in root.iter(f"{WORD}tr")]


def _cell(cell):
    if isinstance(cell.value, float) and "%" in cell.number_format:
        return format(cell.value, f".{len(cell.number_format.partition('.')[2].partition('%')[0])}%")
    return f"{cell.value:,}" if isinstance(cell.value, int) else str(cell.value)


def _xlsx(file):
    book = openpyxl.load_workbook(file, data_only=True)
    return [" | ".join(_cell(cell) for cell in row if cell.value is not None) for sheet in book for row in sheet.iter_rows()]


def _pdf(file):
    return [" ".join(page.extract_text() for page in PdfReader(file).pages)]


def _plain(words):
    return re.sub(r"\s+", " ", words).strip()


def words_of(file):
    """All words of a document, one line for each paragraph or row."""
    return "\n".join(map(_plain, {".docx": _docx, ".xlsx": _xlsx, ".pdf": _pdf}[file.suffix.lower()](file)))


def missing(file, lines):
    """The lines that do not stand in this document."""
    words = words_of(file)
    return [line for line in dict.fromkeys(lines) if not re.search(rf"(?<!\w){re.escape(_plain(line))}(?!\w|[.,]\d)", words)]


def lines_named(now):
    """{document: [(rule or client fact, the line that it names)]}."""
    found = {}
    for name, one in [*now["rules"]["rules"].items(), *((fact["id"], fact) for fact in now["facts"])]:
        for cite in one["cites"]:
            found.setdefault(cite["document"], []).append((name, cite["line"]))
    return found
