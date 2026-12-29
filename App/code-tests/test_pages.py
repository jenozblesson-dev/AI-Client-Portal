"""The pages as a whole: words, rule numbers, the page Tests, the address, and the two helpers in the browser."""
import json
import re
import socket
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from helpers import CLIENT_WEBSITE, PROJECT, PortalTest, code_of, practice
from app import files, staff
from app.client import HOST
from app.clock import START, Clock
from app.database import Database


class WordsOnThePages(PortalTest):
    def test_no_rule_and_no_fixed_text_outside_the_files(self):
        self.check("PC43")

    def test_every_page_says_made_up_and_loads_nothing_from_outside(self):
        browser = self.portal.signed_in("FW2001")
        for address in [*practice._addresses(self.portal.arrived["FW2001"]), "/sign-in", "/nowhere"]:
            page = browser.get(address)
            self.assertIn("Made-up company and data. Personal project.", page.text)
            self.assertNotRegex(page.text, r"https?://|FW2001|\son[a-z]+=")


class StaffPages(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(place.cleanup)
        self.folder = Path(place.name)
        self.clock = Clock(self.folder / "clock.json", seconds=lambda: 1_000_000.0)
        self.clock.start()
        few = {"few": ("A small set", lambda: [practice.line("X1", "Part", "a", "b", False, "why"), practice.line("X2", "Part", "a", "a", True), practice.line("X3", "Part", "a", "Waits", None)], "all")}
        self.app = staff.create_app(self.folder, self.clock, sets=few)
        page = self.browser().post("/set-up").text
        self.passwords = dict(re.findall(r"<td[^>]*>(\w+)</td><td[^>]*>[^<]*</td><td[^>]*><code>([^<]+)</code></td>", page))

    def browser(self):
        return TestClient(self.app, base_url=f"http://{HOST}:8009")

    def signed_in(self, name):
        browser = self.browser()
        browser.post("/sign-in", data={"name": name, "password": self.passwords[name]})
        return browser

    def test_only_the_owner_opens_the_page_tests(self):
        self.assertEqual(self.signed_in("headservice").get("/tests").status_code, 200)
        for name in set(self.passwords) - {"headservice", "leaver"}:
            browser = self.signed_in(name)
            self.assertEqual(browser.get("/").status_code, 200)
            for page in (browser.get("/tests"), browser.post("/tests/run", data={"which": "few"}), browser.post("/tests/clock", data={"day": "2027-02-01", "time": "09:00"})):
                self.assertEqual(page.status_code, 404, name)
            self.assertNotIn("/tests", browser.get("/").text)
        self.assertEqual(self.browser().get("/tests").url.path, "/sign-in")
        self.assertEqual(self.clock.now(), START)

    def test_the_page_for_the_mlro_exists_only_for_two(self):
        """The same answer as for an address that does not exist, and nothing in anybody else's menu."""
        files.write(self.folder / "file-maker" / "for-mlro.json", [{"day": "2027-01-04", "to": ["mlro"], "words": "A field with the name rating arrived. It was dropped.", "client": "FW1010"}])
        for name in set(self.passwords) - {"leaver"}:
            browser = self.signed_in(name)
            page, home = browser.get("/for-the-mlro"), browser.get("/").text
            if name in ("mlro", "senioraml"):
                self.assertIn("FW1010 A field with the name rating arrived", practice.words(page))
                self.assertIn("/for-the-mlro", home)
            else:
                self.assertEqual((page.status_code, page.content), (404, browser.get("/nowhere").content), name)
                self.assertNotRegex(home, "mlro|MLRO|rating", name)

    def test_the_report(self):
        page = practice.words(self.signed_in("headservice").post("/tests/run", data={"which": "few"}))
        self.assertIn("1 of 3 passed, 1 failed, 1 wait for a later story", page)
        self.assertIn("X1 Part a b Fail why X2 Part a a Pass", page)
        self.assertIn("A pretend model stands in for it", page)

    def test_the_clock_goes_on_from_the_newest_drawer(self):
        files.write(self.folder / "portal" / "drawers" / "one.json", {"made_at": "2027-03-01T10:15"})
        files.write(self.folder / "portal" / "drawers" / "two.json", {"made_at": "2027-02-01T10:15"})
        self.clock.start()
        self.assertEqual(f"{self.clock.now()}", "2027-03-01 10:15:00")

    def test_start_again_sets_the_clock_back_and_empties_the_portal(self):
        with practice.Portal() as portal:
            portal.wait(days=9)
            portal.signed_in("FW1002")
            for file in (portal.folder / "client-website").iterdir():
                files.write(self.folder / "file-maker" / "for-service.json", [])
                (self.folder / "client-website").mkdir(exist_ok=True)
                (self.folder / "client-website" / file.name).write_bytes(file.read_bytes())
        self.clock.move_to(START.replace(day=13))
        database = Database(self.folder / "client-website" / "portal.sqlite")
        self.assertTrue(database.rows("SELECT * FROM sign_in") and database.rows("SELECT * FROM notices"))
        browser = self.signed_in("service")
        self.assertEqual(browser.post("/tests/start-again").status_code, 404)
        self.assertTrue(database.rows("SELECT * FROM sign_in"))
        self.signed_in("headservice").post("/tests/start-again")
        self.assertEqual(self.clock.now(), START)
        self.assertEqual([database.rows(f"SELECT * FROM {table['name']}") for table in database.rows("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")].count([]),
                         len(database.rows("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")))
        self.assertFalse((self.folder / "file-maker" / "for-service.json").exists())

    def test_the_clock_moves_forward_only(self):
        browser = self.signed_in("headservice")
        browser.post("/tests/clock", data={"day": "2027-01-05", "time": "10:30"})
        self.assertEqual(f"{self.clock.now()}", "2027-01-05 10:30:00")
        self.assertIn("only be moved forward", browser.post("/tests/clock", data={"day": "2027-01-04", "time": "10:00"}).text)
        self.assertIn("Choose a day", browser.post("/tests/clock", data={"day": "x"}).text)

    def test_who_reads_about_files_that_did_not_fit(self):
        folder = self.folder / "file-maker"
        folder.mkdir()
        (folder / "for-service.json").write_text(json.dumps([{"day": "2027-01-04", "to": ["headservice", "admin"], "words": "The file of a client was refused."}]), encoding="utf-8")
        (folder / "for-mlro.json").write_text(json.dumps([{"day": "2027-01-04", "to": ["mlro"], "words": "A secret line."}]), encoding="utf-8")
        for name in set(self.passwords) - {"leaver"}:
            page = self.signed_in(name).get("/").text
            self.assertEqual("was refused" in page, name in ("headservice", "admin"), name)
            self.assertNotIn("secret", page)


class WithoutTheTestsFolder(PortalTest):
    def test_the_portal_works_and_the_page_tests_says_why_it_cannot_run(self):
        with unittest.mock.patch.object(practice, "TESTS", PROJECT / "not-there"):
            self.assertEqual(self.portal.signed_in("FW1001").get("/").status_code, 200)
            self.assertRaises(practice.NoTests, practice.run_attacks)


class RealServerPages(PortalTest):
    """A real server on a real port, and a real browser when there is one."""
    def setUp(self):
        super().setUp()
        with socket.socket() as free:
            free.bind((HOST, 0))
            self.port = free.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(self.portal.app, host=HOST, port=self.port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self.addCleanup(lambda: (setattr(server, "should_exit", True), thread.join(10)))
        while not server.started:
            time.sleep(0.05)

    def test_another_computer_gets_no_answer(self):
        """The address of this computer in its network stands in for another computer: a website that is open to others answers there."""
        with socket.create_connection((HOST, self.port), timeout=3):
            pass
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asked:  # nothing is sent, it only tells the own address in the network
            try:
                asked.connect(("192.0.2.1", 9))
            except OSError:
                self.skipTest("This computer is in no network.")
            address = asked.getsockname()[0]
        self.assertFalse(address.startswith("127."))
        with self.assertRaises(OSError):
            socket.create_connection((address, self.port), timeout=3)

    def test_the_program_uses_this_address(self):
        for name in ("client.py", "staff.py"):
            self.assertRegex(code_of(name), r"uvicorn\.run\(.*host=HOST")
        self.assertEqual(HOST, "127.0.0.1")

    def test_a_wrong_host_name_is_refused(self):
        page = TestClient(self.portal.app, base_url="http://other.example").get("/sign-in")
        self.assertEqual(page.status_code, 400)

    def test_warning_kept_form_and_back_in_a_browser(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright is not installed.")
        shared = Path("/opt/pw-browsers/chromium")
        with sync_playwright() as play:
            try:
                chrome = play.chromium.launch(executable_path=str(shared) if shared.exists() else None)
            except Exception:
                self.skipTest("There is no browser.")
            context = chrome.new_context(base_url=f"http://{HOST}:{self.port}")
            page = context.new_page()
            problems = []
            page.on("pageerror", lambda error: problems.append(str(error)))
            self.portal.register("FW2001")
            self._sign_in(page, "FW2001")
            page.click("text=Take money out")
            page.select_option("select", "AC2001-1")
            with page.expect_response("**/keep"):
                page.fill("input[name=amount]", "2,500.00")
            self.portal.wait(minutes=8)
            page.reload()  # a visit, so the time starts again
            self.assertEqual(page.input_value("input[name=amount]"), "2,500.00")
            self.assertTrue(page.is_hidden(".soon"))
            page.clock.install()
            self.portal.wait(minutes=9)
            page.reload()
            self.portal.wait(minutes=8, seconds=30)
            page.clock.run_for(16_000)
            page.wait_for_selector(".soon:visible")
            page.click("button:text('Stay signed in')")
            page.wait_for_selector(".soon", state="hidden")
            self.portal.wait(minutes=10)
            page.clock.run_for(16_000)
            page.wait_for_url("**/signed-out*")
            self.assertIn("It was not sent", page.inner_text("main"))
            page.go_back()
            page.wait_for_url("**/sign-in")
            self.assertNotIn("Priya", page.content())
            self.assertEqual(problems, [])
            chrome.close()

    def _sign_in(self, page, client):
        page.goto("/sign-in")
        page.fill("input[name=number]", client)
        page.fill("input[name=password]", practice.RIGHT_PASSWORD)
        page.click("button:text('Go on')")
        page.fill("input[name=code]", self.portal.last_code())
        page.click("button:text('Sign in')")
        page.wait_for_selector("h1:has-text('Good morning')")


class PracticePartners(unittest.TestCase):
    def test_they_share_no_code_with_the_portal(self):
        """Only the test runner knows both."""
        partners = sorted((PROJECT / "practice-partners").glob("*.py"))
        self.assertEqual([file.name for file in partners], ["change_agent.py", "common.py", "control_centre.py", "core_admin.py", "crm.py", "practice_answers.py", "run.py"])
        for file in partners:
            self.assertNotRegex(file.read_text(encoding="utf-8").replace("from app.saving import again", ""), r"(from|import) app\b", file.name)  # only trying again after a refused file is shared
        self.assertNotRegex((PROJECT / "app" / "saving.py").read_text(encoding="utf-8"), r"(from|import) app\b")
        for file in (PROJECT / "app").glob("*.py"):
            if file.name != "practice_portal.py":
                self.assertNotRegex(file.read_text(encoding="utf-8"), r"practice-partners|import (core_admin|crm|common)\b", file.name)


if __name__ == "__main__":
    unittest.main()
