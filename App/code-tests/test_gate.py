"""The sign-in design: both websites use it."""
import re
import unittest

from helpers import PROJECT, PortalTest

from app.practice_staff import Staff

STATIC = PROJECT / "app" / "static"


def styles(page):
    return re.findall(r'<link rel="stylesheet" href="/static/([^"]+)">', page.text)


class SignInDesign(PortalTest):
    def test_the_clients_pages(self):
        for address, heading in (("/sign-in", "Client portal"), ("/signed-out", "Client portal"), ("/registered", "Client portal"), ("/register", "Set up your sign-in"), ("/register?new=yes", "Choose a new password"), ("/sign-in/code", "Sign in"), ("/register/code", "Save the password")):
            page = self.portal.browser().get(address)
            self.assertEqual(styles(page), ["sign-in.css", "sign-in-client.css"], address)
            self.assertIn(f"<h1>{heading}</h1>", page.text)
            self.assertIn('class="leaf"', page.text)
            self.assertEqual("0113 496 0440" in page.text, heading != "Client portal", address)

    def test_what_a_client_needs_is_still_there(self):
        page = self.portal.browser().get("/sign-in").text
        for one in ('name="number"', 'name="password"', 'href="/register"', 'href="/apply"', 'href="/practice-phone"'):
            self.assertIn(one, page)

    def test_the_first_page_says_what_it_is_for(self):
        """No line about the code and no telephone number stand on it."""
        for address in ("/sign-in", "/signed-out", "/registered"):
            page = self.portal.browser().get(address).text
            self.assertIn("<h2>See your money, ask for a payment, write to us</h2>", page)
            for name in ("Set up your sign-in", "Become a client", "Forgot password?"):
                self.assertIn(f">{name}</a>", page)
            self.assertNotRegex(page, "never ask|08:30")
        self.assertIn('href="/register?new=yes">Forgot password?', page)
        browser = self.portal.browser()
        self.assertNotIn("See your money", browser.get("/register").text)
        self.assertIn("0113 496 0440", browser.post("/sign-in/code", data={"code": "000000"}).text)

    def test_a_wrong_try_stands_above_the_boxes(self):
        browser = self.portal.browser()
        browser.post("/sign-in", data={"number": "FW1001", "password": "wrong"})
        page = browser.post("/sign-in/code", data={"code": "000000"}).text
        self.assertRegex(page, r'<p class="wrong" role="alert">')
        self.assertLess(page.index('class="wrong"'), page.index('name="number"'))

    def test_the_staff_page_takes_the_template_as_it_is(self):
        staff = Staff(self.portal)
        page = staff.browser().get("/sign-in")
        self.assertEqual(styles(page), ["sign-in.css"])
        self.assertIn("<h1>Client portal</h1>", page.text)
        self.assertNotRegex(re.sub(r"<[^>]+>", " ", page.text), r"(?i)\bstaff\b|for clients")
        self.assertNotIn("<a ", page.text)

    def test_the_shared_file_is_not_changed(self):
        """Every tool has the same one. What only the portal needs stands in sign-in-client.css."""
        self.assertTrue((STATIC / "sign-in.css").read_text(encoding="utf-8").startswith("/* The sign-in page of every Fernhaven tool."))


if __name__ == "__main__":
    unittest.main()
