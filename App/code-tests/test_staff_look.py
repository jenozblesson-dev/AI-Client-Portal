"""The look that all staff tools share on the staff website. The clients' pages keep their own."""
import hashlib
import re
import threading
import time
import unittest

import uvicorn

from helpers import PROJECT, PortalTest
from app.practice_portal import Portal
from app.practice_staff import CLIENT, Staff
from test_look import AXE, BROWSER, CAN_FOCUS, CUT, FOCUSED, LEVELS, sync_playwright

STATIC = PROJECT / "app" / "static"
SHARED = {"base.css": "ec8ca3f73bc410b9", "staff.css": "68114ef275d7cd2e", "staff.js": "95f45aeba9e76cd6", "sign-in.css": "34bd0a35c811a8c2", "sign-in.js": "da3aa12a10e61f75", "logo-green.svg": "8b55b072072da3e9"}
PAGES = {"headservice": ("/", "/clients", f"/clients/{CLIENT}", "/questions", "/ai", "/texts", "/tests", "/nowhere"), "service": ("/", f"/clients/{CLIENT}", "/questions", *(f"/clients/FW1001/sees/{part}" for part in ("", "accounts", "messages", "details", "take-money-out"))),
         "mlro": ("/", "/for-the-mlro"), "admin": ("/",), "teamleader": ("/", "/ai"), "complaints": ("/", "/questions")}
LONG = "My mother Wilhelmina-Alexandrina Featherstonehaugh-Cholmondeley asks: averyveryverylongwordwithoutanyspaceatallinthemiddleofit. " * 3


def styles(page):
    return re.findall(r'<link rel="stylesheet" href="/static/([^"]+)">', page)


def ask_us(portal, client="FW1001", words="Please call me about my letter."):
    portal.signed_in(client).post("/messages", data={"words": words})


class StaffFrame(PortalTest):
    def setUp(self):
        super().setUp()
        self.staff = Staff(self.portal)

    def pages(self):
        for name, addresses in PAGES.items():
            browser = self.staff.signed_in(name)
            for address in addresses:
                yield f"{name} {address}", browser.get(address).text

    def test_the_shared_files_are_unchanged(self):
        for file, print_ in SHARED.items():
            self.assertEqual(hashlib.sha256((STATIC / file).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16], print_, file)

    def test_every_page_has_the_frame(self):
        for where, page in self.pages():
            self.assertEqual(styles(page), ["base.css", "staff.css", "staff-portal.css"], where)
            self.assertIn('<header><a class="brand" href="/">', page, where)
            self.assertNotRegex(page, r"<[^>]* style=|<script(?![^>]* src=)", where)
            self.assertLessEqual(len(re.findall(r'class="green"', page)), 1, where)
            self.assertEqual('<nav class="menu"' in page, "/nowhere" not in where, where)

    def test_the_menu_shows_where_you_are_and_who_you_are(self):
        page = self.staff.signed_in("service").get("/questions").text
        self.assertEqual(re.findall(r'<a href="([^"]+)" aria-current="page">([^<]+)', page), [("/questions", "Questions for us")])
        self.assertRegex(page, r'<div class="who">[^<]+<span>[^<]+</span></div>')

    def test_the_clients_pages_keep_their_own_look(self):
        self.assertEqual(styles(self.portal.signed_in("FW1001").get("/").text), ["base.css", "portal.css"])

    def test_home_says_how_many_messages_wait(self):
        browser = self.staff.signed_in("service")
        self.assertNotIn('class="green"', browser.get("/").text)
        self.assertIn("No message waits for you.", browser.get("/").text)
        ask_us(self.portal)
        self.assertIn('<p class="main">1 message from a client</p>', browser.get("/").text)
        ask_us(self.portal, "FW1002")
        page = browser.get("/").text
        self.assertIn('<p class="main">2 messages from clients</p>', page)
        self.assertIn('href="/questions">Read them</a>', page)

    def test_home_greets_with_the_date(self):
        """The same in all staff tools."""
        for name in self.staff.names:
            page = self.staff.signed_in(name)
            if page.get("/").url.path == "/":
                first = self.staff.app.state.staff.get(name)["person"].split()[0]
                self.assertIn(f'<h1>Good day, {first}</h1>\n<p class="note">Monday 4 January 2027</p>', page.get("/").text, name)
        self.assertIn("<title>Home - Client portal</title>", self.staff.signed_in("service").get("/").text)

    def test_the_pages_on_home_have_a_button_with_a_name(self):
        page = self.staff.signed_in("service").get("/").text
        self.assertIn('<a class="button quiet" href="/questions" aria-label="Open Questions for us">Open</a>', page)

    def test_home_lists_the_pages_of_this_person(self):
        self.assertIn("For the MLRO", self.staff.signed_in("mlro").get("/").text)
        for name in ("service", "headservice", "admin", "complaints"):
            self.assertNotIn("MLRO", self.staff.signed_in(name).get("/").text, name)
        self.assertNotIn("message", re.search("<main.*</main>", self.staff.signed_in("mlro").get("/").text, re.S)[0].lower())

    def test_only_who_may_look_up_a_client_can_find_one(self):
        for name in self.staff.names:
            browser = self.staff.signed_in(name)
            page = browser.get("/clients")
            self.assertEqual('class="find"' in browser.get("/").text, page.status_code == 200 and page.url.path == "/clients", name)
        self.assertTrue(self.staff.signed_in("service").post("/clients/find", data={"number": "fw1010"}).url.path.endswith("/clients/FW1010"))

    def test_the_sign_in_page_says_what_the_pages_are_for(self):
        page = self.staff.browser().get("/sign-in").text
        self.assertEqual(styles(page), ["sign-in.css"])
        self.assertIn('<main class="gate first"><div class="hello"><h2>Help clients with the portal and read what they write</h2></div>', page)


@unittest.skipUnless(sync_playwright, "Playwright is not on this computer")
class StaffLookPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.portal = Portal()
        cls.addClassCleanup(cls.portal.close)
        cls.staff = Staff(cls.portal)
        ask_us(cls.portal, words=LONG)
        ask_us(cls.portal, CLIENT, "I want to complain. Nobody called me back.")
        cls.staff.answer(3)
        cls.server = uvicorn.Server(uvicorn.Config(cls.staff.app, host="127.0.0.1", port=0, log_level="error"))
        running = threading.Thread(target=cls.server.run, daemon=True)
        running.start()
        cls.addClassCleanup(lambda: (setattr(cls.server, "should_exit", True), running.join(10)))
        while not cls.server.started:
            time.sleep(0.05)
        cls.address = f"http://127.0.0.1:{cls.server.servers[0].sockets[0].getsockname()[1]}"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=BROWSER)
        cls.addClassCleanup(cls.browser.close)
        cls.signed_in = {name: cls._sign_in(name) for name in PAGES}

    @classmethod
    def _sign_in(cls, name):
        page = cls.browser.new_context().new_page()
        page.goto(f"{cls.address}/sign-in")
        page.fill("[name=name]", name)
        page.fill("[name=password]", cls.staff.passwords[name])
        page.click("main button.go")
        return page

    def every_page(self, wide=1360):
        nobody = self.browser.new_context(viewport={"width": wide, "height": 900}).new_page()
        nobody.goto(f"{self.address}/sign-in")
        yield "sign-in", nobody
        for name, addresses in PAGES.items():
            page = self.signed_in[name]
            page.set_viewport_size({"width": wide, "height": 900})
            for address in addresses:
                page.goto(self.address + address)
                yield f"{name} {address}", page

    def test_nothing_is_cut_off_and_no_page_scrolls_sideways(self):
        for wide in (1360, 768, 390, 360):
            for name, page in self.every_page(wide):
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, f"{name} at {wide}")
                if wide <= 390:
                    self.assertEqual(page.evaluate(CUT), [], f"{name} at {wide}")

    def test_no_fault_of_level_a_or_aa(self):
        faults = []
        for wide in (1360, 390):
            for name, page in self.every_page(wide):
                page.evaluate(AXE)
                found = page.evaluate("levels => axe.run(document, {runOnly: {type: 'tag', values: levels}})", LEVELS)
                self.assertGreater(len(found["passes"]), 5, name)
                faults += [f"{name} at {wide}: {one['id']} {one['nodes'][0]['target']}" for one in found["violations"]]
        self.assertEqual(faults, [])

    def test_the_keyboard_reaches_everything_and_shows_where_it_is(self):
        for name, page in self.every_page():
            wanted, stops = page.evaluate(CAN_FOCUS), {}
            for _ in range(2 * wanted + 5):
                page.keyboard.press("Tab")
                one = page.evaluate(FOCUSED)
                if one:
                    stops[one["stop"]] = one
            self.assertEqual(len(stops), wanted, name)
            self.assertTrue(all(one["outline"] and one["there"] for one in stops.values()), f"{name} {stops}")

    def test_the_menu_on_a_phone(self):
        page = self.signed_in["service"]
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(self.address)
        self.assertFalse(page.is_visible("#pages"))
        page.click("#open")
        self.assertEqual((page.is_visible("#pages"), page.get_attribute("#open", "aria-expanded")), (True, "true"))
        page.click("#pages a:text('Questions for us')")
        self.assertTrue(page.url.endswith("/questions"))

    def test_the_owners_sizes(self):
        page = self.signed_in["headservice"]
        for wide, (letters, box, lowest) in {1360: (14, 14, 35), 390: (15, 16, 44)}.items():
            page.set_viewport_size({"width": wide, "height": 900})
            for address in ("/clients", "/tests", "/ai"):
                page.goto(self.address + address)
                size = page.evaluate("""() => { const px = (one, what) => parseFloat(getComputedStyle(one)[what]), all = name => [...document.querySelectorAll(name)].filter(e => e.checkVisibility());
                    return [px(document.body, 'fontSize'), Math.min(...all('input:not([type=checkbox]), select').map(e => px(e, 'fontSize'))), Math.min(...all('main button').map(e => e.getBoundingClientRect().height))]; }""")
                self.assertEqual(size[:2], [letters, box], f"{address} at {wide}")
                self.assertGreaterEqual(size[2], lowest, f"{address} at {wide}")


if __name__ == "__main__":
    unittest.main()
