"""Registering, signing in and signing out."""
import unittest
from concurrent.futures import ThreadPoolExecutor

from helpers import PortalTest, practice
from app.client import COOKIE
from app.practice import RIGHT_PASSWORD, START, shows, words
from app.rules import rule


class PracticeSignInPages(PortalTest):
    def test_the_17_practice_sign_ins(self):
        self.all_pass(practice.run_sign_ins(), 17)

    def test_refusals_take_the_same_time(self):
        self.portal.register("FW1001")
        self.assertLess(practice._apart(self.portal, "FW1001", "FW9999"), practice.CLOSE_ENOUGH)
        self.assertLess(practice._registering_apart(self.portal), practice.CLOSE_ENOUGH)


class RegisterPages(PortalTest):
    def test_password_length(self):
        self.check("PC4")

    def test_phone_changed_a_short_time_ago(self):
        self.check("PC6")

    def test_phone_changed_long_enough_ago(self):
        for changed, codes in (("2026-12-05", 0), ("2026-12-04", 1)):  # 30 and 31 days before 4 January
            self.portal.messages.clear()
            self.portal.in_door("FW1003")["phone_changed_on"] = changed
            self.portal.arrive()
            self.portal.browser().post("/register", data={"number": "FW1003", "born": "1962-12-02"})
            self.assertEqual(len(self.portal.messages), codes, changed)

    def test_22_of_the_40_clients_get_a_code(self):
        for line in self.portal.crm.door:
            self.portal.browser().post("/register", data={"number": line["client"], "born": line["date_of_birth"] or ""})
        self.assertEqual((len(self.portal.crm.door), len(self.portal.messages)), (40, 22))

    def test_the_page_is_the_same_for_everybody(self):
        pages = [self.portal.browser().post("/register", data={"number": client, "born": "1971-08-23"}) for client in ("FW1001", "FW1008", "FW9999")]
        self.assertEqual(len({(str(page.url), page.content, page.status_code) for page in pages}), 1)

    def test_a_short_password_uses_up_nothing(self):
        """The client can type a longer one with the same code."""
        browser = self.portal.browser()
        browser.post("/register", data={"number": "FW1001", "born": "1971-08-23"})
        code = self.portal.last_code()
        browser.post("/register/code", data={"code": code, "password": "short"})
        self.assertTrue(shows(browser.post("/register/code", data={"code": code, "password": RIGHT_PASSWORD}), "password_saved"))

    def test_notices_after_a_registration_and_a_new_password(self):
        both = [("signin_notice", "email"), ("signin_notice", "letter")]
        self.portal.register("FW1001")
        self.assertEqual(self.portal.notices("FW1001"), both)
        self.portal.register("FW1001", "a new practice password")
        self.assertEqual(self.portal.notices("FW1001"), both * 2)

    def test_a_code_for_a_sign_in_does_not_change_the_password(self):
        self.portal.register("FW1001")
        browser = self.portal.browser()
        browser.post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        page = browser.post("/register/code", data={"code": self.portal.last_code(), "password": "a stolen password"})
        self.assertTrue(shows(page, "signin_wrong"))
        self.assertTrue(self.portal.signed_in("FW1001").cookies.get(COOKIE))


class SignInPages(PortalTest):
    def setUp(self):
        super().setUp()
        self.portal.register("FW1001")

    def test_harriet_signs_in_and_out(self):
        browser = self.portal.signed_in("FW1001")
        self.assertIn("Good morning, Harriet Colwell.", words(browser.get("/")))
        page = browser.post("/sign-out")
        self.assertTrue(shows(page, "signed_out"))
        self.assertNotIn("Harriet", page.text)
        self.assertEqual(browser.get("/").url.path, "/sign-in")

    def test_the_password_alone_opens_nothing(self):
        browser = self.portal.browser()
        page = browser.post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        self.assertEqual(page.url.path, "/sign-in/code")
        for address in ("/", "/accounts", "/details"):
            self.assertEqual(browser.get(address).url.path, "/sign-in")

    def test_a_right_and_a_wrong_password_lead_to_the_same_page(self):
        pages = [self.portal.browser().post("/sign-in", data={"number": number, "password": password}).content
                 for number, password in (("FW1001", RIGHT_PASSWORD), ("FW1001", "wrong"), ("FW9999", "wrong"))]
        self.assertEqual(len(set(pages)), 1)

    def test_a_code_works_once(self):
        browser = self.portal.signed_in("FW1001")
        browser.post("/sign-out")
        self.assertTrue(shows(browser.post("/sign-in/code", data={"code": self.portal.last_code()}), "signin_wrong"))
        self.assertEqual(browser.get("/").url.path, "/sign-in")

    def test_a_code_belongs_to_one_browser(self):
        mine, other = self.portal.browser(), self.portal.browser()
        mine.post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        code = self.portal.last_code()
        other.post("/sign-in", data={"number": "FW1001", "password": "wrong"})
        self.assertTrue(shows(other.post("/sign-in/code", data={"code": code}), "signin_wrong"))
        self.assertEqual(other.get("/").url.path, "/sign-in")

    def test_many_tries_at_the_same_moment_do_not_help(self):
        browsers = [self.portal.browser() for _ in range(20)]
        for browser in browsers:
            browser.post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        with ThreadPoolExecutor(20) as pool:
            pages = list(pool.map(lambda browser: browser.post("/sign-in/code", data={"code": "no code"}), browsers))
        looked_at = sum(shows(page, "signin_wrong") for page in pages)
        self.assertEqual((looked_at, sum(shows(page, "signin_pause") for page in pages)), (rule("wrong_tries", START) - 1, 21 - rule("wrong_tries", START)))
        self.assertEqual(self.portal.notices("FW1001").count(("pause_notice", "email")), 1)

    def test_the_right_code_during_a_pause_does_not_work(self):
        waiting = self.portal.browser()
        waiting.post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        code = self.portal.last_code()
        for _ in range(rule("wrong_tries", START)):
            self.portal.wrong_try("FW1001")
        self.assertTrue(shows(waiting.post("/sign-in/code", data={"code": code}), "signin_pause"))
        self.assertEqual(waiting.get("/").url.path, "/sign-in")

    def test_a_right_sign_in_clears_the_wrong_tries(self):
        for _ in range(rule("wrong_tries", START) - 1):
            self.portal.wrong_try("FW1001")
        self.portal.signed_in("FW1001")
        self.assertEqual(self.portal.tries("FW1001"), 0)

    def test_no_password_and_no_code_is_in_any_file(self):
        self.portal.signed_in("FW1001")
        codes = [words[-90:] for _, words, _ in self.portal.messages]
        self.assertTrue(codes)
        secrets = [RIGHT_PASSWORD, *(practice.re.search(r"\b\d{6}\b", words)[0] for _, words, _ in self.portal.messages)]
        saved = b"".join(file.read_bytes() for file in (self.portal.folder / "client-website").iterdir())
        self.assertIn(b"FW1001", saved)
        self.assertEqual([secret for secret in secrets if secret.encode() in saved], [])


class SignOutPages(PortalTest):
    def test_warning_sign_out_and_the_form_that_stays(self):
        self.check("PC5")

    def test_a_visit_starts_the_time_again_but_the_question_about_it_does_not(self):
        browser = self.portal.signed_in("FW1001")
        for _ in range(3):
            self.portal.wait(minutes=9)
            self.assertEqual(browser.get("/").url.path, "/")
        self.portal.wait(minutes=9)
        self.assertEqual(browser.get("/time-left").json(), {"seconds": 60})
        self.portal.wait(minutes=1)
        self.assertEqual(browser.get("/time-left").json(), {"seconds": 0})
        self.assertEqual(browser.get("/").url.path, "/sign-in")


if __name__ == "__main__":
    unittest.main()
