"""Working days, with the bank holidays of the rule bank_holidays_england. From 2030 the list is empty."""
import json
import unittest
from datetime import date, datetime
from types import SimpleNamespace

from helpers import PortalTest
from app import packet
from app.contact import Contact
from app.days import working_day, working_days
from app.rules import DATA


class Days(unittest.TestCase):
    def test_each_year_has_its_own_list(self):
        for day, works in (("2026-12-28", False), ("2027-01-04", True), ("2027-05-31", False), ("2028-01-03", False), ("2028-05-31", True), ("2029-12-26", False), ("2029-12-27", True), ("2027-01-02", False)):
            self.assertIs(working_day(date.fromisoformat(day)), works, day)

    def test_a_year_without_a_list(self):
        self.assertIsNone(working_day(date(2030, 1, 2)))
        self.assertIsNone(working_day(date(2025, 12, 24)))
        self.assertIs(working_day(date(2030, 1, 5)), False)  # a Saturday in any case
        self.assertEqual(working_days("2029-12-24", "2029-12-31"), 3)
        self.assertIsNone(working_days("2029-12-24", "2030-01-02"))

    def test_working_days_that_are_not_known_are_left_out(self):
        drawer = json.loads((DATA / "practice-drawers" / "FW1001.json").read_text(encoding="utf-8")) | {"requests": [{"number": "W900", "asked_on": "2029-12-28", "paid_on": "2030-01-03"}]}
        self.assertEqual(packet._took(drawer), [])
        drawer["requests"][0]["paid_on"] = "2029-12-31"
        self.assertEqual(packet._took(drawer), ["Request W900 took 1 working days."])


class AfterTheLastList(PortalTest):
    def test_nothing_stops(self):
        """The record gets its day line on each weekday, and a change of a detail still waits."""
        answers = self.portal.app.state.answers
        contact, record = Contact(answers.database, self.portal.now, None, None), answers.record
        session, drawer = SimpleNamespace(client="FW1006"), {"contact": {"email": "old@mail.example"}}
        with contact.database.change() as db:
            db.execute("INSERT INTO changes (client, field, old, new, at) VALUES ('FW1006', 'email', 'old@mail.example', 'new@mail.example', '2029-12-31T10:00:00')")
        self.portal.time = datetime(2030, 1, 2, 17, 30)
        self.assertEqual(contact.open_changes(session, drawer), {"email"})
        record.close_the_day(self.portal.time)
        self.assertEqual([line["kind"] for line in map(json.loads, record.file.read_text(encoding="utf-8").splitlines())], ["day"])


if __name__ == "__main__":
    unittest.main()
