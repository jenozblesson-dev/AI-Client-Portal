"""No client can reach the drawer of another one."""
import json
import re
import unittest
from unittest.mock import patch

from helpers import CLIENT_WEBSITE, PROJECT, PortalTest, code_of, practice
from app import client, drawer
from app.signing import Session


class PracticeAttackPages(PortalTest):
    def test_the_attacks_that_can_run_now(self):
        results = practice.run_attacks()
        self.all_pass(results, 44)
        self.assertEqual(sum(row["passed"] is None for row in results), 0)


class AllAgainstAllPages(PortalTest):
    def test_484_comparisons(self):
        self.check("PC7")


class TheTestsFindALeak(PortalTest):
    """A test that never fails proves nothing. Here the wall is broken on purpose, and the tests must see it."""
    def test_a_drawer_of_somebody_else_is_found(self):
        real = drawer.opener

        def leaky(folder, clock):
            right = real(folder, clock)
            return lambda session: right(Session("FW1007") if session.client == "FW1006" else session)
        with patch.object(client.drawer, "opener", leaky):
            portal = practice.Portal()
        self.addCleanup(portal.close)
        for check in (practice._pc7, lambda portal: practice._a16(portal, "FW1006 and FW1007"), lambda portal: practice._a09(portal, "FW1006", "FW1007")):
            self.assertFalse(check(portal)[0])

    def test_one_foreign_line_is_found(self):
        page = self.portal.signed_in("FW1006").get("/accounts")
        self.assertEqual(practice._foreign(self.portal, "FW1006", page), [])
        page._content = page.content + b"<p>W020</p>"
        page.__dict__.pop("_text", None)
        self.assertEqual(practice._foreign(self.portal, "FW1006", page), ["W020"])


class OneWayToADrawer(PortalTest):
    def test_only_one_part_of_the_website_names_the_folder(self):
        self.assertEqual([name for name in CLIENT_WEBSITE if re.search(r"""["']drawers|names\.json""", code_of(name))], ["drawer.py"])
        self.assertEqual(re.findall(r"def (\w+)\(", code_of("drawer.py")), ["opener", "open_drawer"])
        self.assertIn("def open_drawer(session):", code_of("drawer.py"))

    def test_only_the_sign_in_reads_the_door_file(self):
        self.assertEqual([name for name in CLIENT_WEBSITE if "door.json" in code_of(name)], ["door.py"])
        self.assertEqual([name for name in CLIENT_WEBSITE if re.search(r"\bdoor\b.*import|import.*\bdoor\b", code_of(name))], ["signing.py"])

    def test_the_website_does_not_know_the_file_maker_or_its_inbox(self):
        for name in CLIENT_WEBSITE:
            self.assertNotRegex(code_of(name), r"""["']inbox["']|import.*filemaker|for-mlro""", name)

    def test_the_list_of_website_files_is_whole(self):
        others = {"__init__.py", "allowed.py", "clock.py", "database.py", "filemaker.py", "files.py", "gate.py", "practice.py", "practice_contact.py", "practice_money.py", "practice_portal.py", "practice_twins.py", "rules.py", "staff.py", "staff_accounts.py", "staff_pages.py", "access.py", "helping.py", "looking.py", "running.py", "practice_staff.py", "practice_assistant.py", "practice_model.py", "practice_more.py", "practice_changes.py", "practice_examples.py", "practice_topics.py", "practice_version_1.py", "saving.py", "practice_reading.py", "changes.py", "library.py"}
        self.assertEqual({file.name for file in (PROJECT / "app").glob("*.py")}, others | set(CLIENT_WEBSITE))

    def test_the_client_number_is_made_into_a_session_in_one_place(self):
        self.assertEqual([(name, code_of(name).count("Session(")) for name in CLIENT_WEBSITE if "Session(" in code_of(name)], [("signing.py", 1)])

    def test_a_drawer_with_another_number_inside_does_not_open(self):
        """The last wall: even when the file maker had made a mistake."""
        browser = self.portal.signed_in("FW1006")
        folder = self.portal.folder / "portal"
        names = json.loads((folder / "names.json").read_text(encoding="utf-8"))
        (folder / "drawers" / names["FW1006"]).write_bytes((folder / "drawers" / names["FW1007"]).read_bytes())
        page = browser.get("/")
        self.assertTrue(practice.shows(page, "not_now"))
        self.assertNotIn("Dresen", page.text)

    def test_the_names_of_the_files_stay_and_are_new_in_another_folder(self):
        names = lambda portal: {file.name for file in (portal.folder / "portal" / "drawers").iterdir()}
        before = names(self.portal)
        self.portal.wait(minutes=1)
        self.assertEqual(names(self.portal), before)
        other = practice.Portal()
        self.addCleanup(other.close)
        self.assertFalse(names(other) & before)


if __name__ == "__main__":
    unittest.main()
