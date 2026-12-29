"""The wishes form, the three options, the summary and "How we use AI"."""
import json
import re
import unittest

from helpers import PROJECT, PortalTest
from app import facts
from app.practice_more import PEOPLE, summary_links
from app.practice_portal import START, shows, words
from app.rules import fill, text


class MorePages(PortalTest):
    def test_the_summary(self):
        self.check("PC47")

    def test_the_wishes_form(self):
        self.check("PC48")

    def test_the_options(self):
        self.check("PC49")

    def test_wishes_that_are_not_whole(self):
        browser = self.portal.signed_in("FW1001")
        for wrong in ({}, {"name1": "Rowan Ashdown", "share1": "100"}, {"name1": "Rowan Ashdown", "related1": "Daughter", "share1": "one hundred"}, PEOPLE | {"share1": "120", "share2": "-20"}, PEOPLE | {"share1": "100", "share2": "0"}):
            page = browser.post("/wishes", data=wrong)
            self.assertTrue(shows(page, "wishes_empty") or shows(page, "wishes_shares"), wrong)
        self.portal.wait(minutes=1)
        self.assertEqual(self.portal.crm.papers, [])

    def test_wishes_wait_for_the_next_visit(self):
        browser = self.portal.signed_in("FW1001")
        browser.post("/wishes/keep", data={"name1": "Rowan Ashdown"})
        page = self.portal.signed_in("FW1001").get("/wishes")
        self.assertTrue(shows(page, "form_kept") and 'value="Rowan Ashdown"' in page.text)
        self.assertNotIn("Rowan", self.portal.signed_in("FW1003").get("/wishes").text)

    def test_the_summary_is_the_same_each_time(self):
        browser = self.portal.signed_in("FW1018")
        links = summary_links(browser.get("/summary"))
        self.assertEqual([browser.get(link).content for link in links], [browser.get(link).content for link in links])
        self.assertTrue(all("attachment" in browser.get(link).headers["Content-Disposition"] for link in links))

    def test_how_we_use_ai(self):
        page = self.portal.signed_in("FW1002").get("/how-we-use-ai")
        self.assertTrue(all(shows(page, name) for name in ("ai_notice", "ai_sees", "auto_checks")), words(page))


class Numbers(unittest.TestCase):
    def test_the_parts_in_company_shares(self):
        """The page and the client fact CF17 say the same."""
        rules = json.loads((PROJECT / "data" / "rules.json").read_text(encoding="utf-8"))
        shares = [f"{part}" for part in rules["rules"]["company_shares"]["values"][0]["value"]]
        fact = next(one["text"] for one in facts.FACTS if one["id"] == "CF17")
        self.assertEqual(re.findall(r"(\d+)%", fill(fact, "2027-01-04")), shares)
        self.assertEqual(re.findall(r"\d+%", fact), [])  # they come from the rule, so one change moves both

    def test_all_client_facts_are_checked(self):
        """The file belongs to client-facts.json. When one of the two changes alone, the test copy would lose facts without a word."""
        self.assertEqual([one["id"] for one in facts.load(test_copy=True) if one["checked"] != "2026-12-26" and not one["approved"]], [])  # a changed one comes through the door, with approvals
        self.assertEqual({one["checked"] for one in facts.load(test_copy=False)}, {None})
        self.assertEqual(len(facts.usable(START.date(), facts.load(test_copy=True))), 28)
        self.assertIn("6 people", text("wishes_help", START))


if __name__ == "__main__":
    unittest.main()
