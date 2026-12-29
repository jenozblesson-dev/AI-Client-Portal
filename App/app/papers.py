"""Looks at the kind and the size of a paper that a client sends. Nothing in it is read, and no AI sees it. The CRM reads it later."""
import subprocess
import sys
from pathlib import Path

from app.rules import rule

LOOK = Path(__file__).with_name("paper_look.py")
MEGABYTE = 1024 * 1024
PNG, PNG_END = b"\x89PNG\r\n\x1a\n", b"IEND\xaeB`\x82"
JPG, JPG_END = b"\xff\xd8\xff", b"\xff\xd9"


def most_bytes(today):
    return rule("upload_mb", today) * MEGABYTE


def ending(data, today):
    """.pdf, .jpg or .png by what is in the file, whatever its name says. None when we cannot take it."""
    if len(data) > most_bytes(today):
        return None
    if data.startswith(PNG) and PNG_END in data[-64:]:
        return ".png"
    if data.startswith(JPG) and JPG_END in data[-1024:]:
        return ".jpg"
    if data.startswith(b"%PDF-") and _pages(data, rule("paper_look_seconds", today)) in range(1, rule("upload_pages", today) + 1):
        return ".pdf"
    return None


def _pages(data, seconds):
    """The number of pages, or 0 when the look took too long, or the file has a password or is broken."""
    try:
        look = subprocess.run([sys.executable, "-I", str(LOOK)], input=data, capture_output=True, timeout=seconds, check=True)
        return int(look.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        return 0
