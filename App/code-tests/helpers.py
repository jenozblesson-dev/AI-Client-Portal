"""Shared by the tests: a whole portal in a folder that is thrown away, with a clock that the test moves."""
import re
import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from app import practice  # noqa: E402
from app.practice_changes import CLIENT_WEBSITE  # noqa: E402, F401



class PortalTest(unittest.TestCase):
    def setUp(self):
        self.portal = practice.Portal()
        self.addCleanup(self.portal.close)

    def check(self, item):
        passed, found = practice.CHECKS[item][1](self.portal)
        self.assertTrue(passed, found)

    def all_pass(self, results, count):
        self.assertEqual([(row["item"], row["actual"], row["reason"]) for row in results if row["passed"] is False], [])
        self.assertEqual(sum(row["passed"] is True for row in results), count)


def code_of(name):
    return (PROJECT / "app" / name).read_text(encoding="utf-8")


def main_part(page):
    return re.search(r"<main.*</main>", page.text, re.S)[0]
