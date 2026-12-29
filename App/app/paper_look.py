"""A small program of its own: a PDF comes in, the number of its pages goes out. The number is 0 when it has a password or is broken.

papers.py stops it when it takes too long, so a PDF that never ends cannot hold up the portal."""
import io
import sys

from pypdf import PdfReader
from pypdf.errors import PyPdfError


def pages(data):
    try:
        reader = PdfReader(io.BytesIO(data))
        return 0 if reader.is_encrypted else len(reader.pages)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, OSError, RecursionError):
        return 0


if __name__ == "__main__":
    print(pages(sys.stdin.buffer.read()))
