"""The pages in a real browser: axe-core, the keyboard, large letters and three widths (PC44, PC45, and the size of the letters for PC49).

It needs Playwright with a Chromium. Without them these tests are left out, and the run says so. axe.min.js is axe-core 4.14.1 of Deque Systems
(Mozilla Public License 2.0, https://github.com/dequelabs/axe-core). It is used only here and never by the portal."""
import os
import re
import threading
import time
import unittest
from pathlib import Path

import uvicorn

import test_applying as applicants
from helpers import practice
from app.practice_portal import RIGHT_PASSWORD, Portal
from app.practice_reading import paper

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

AXE = Path(__file__).with_name("axe.min.js").read_text(encoding="utf-8")
BROWSER = os.environ.get("PORTAL_TEST_BROWSER") or ("/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None)
LEVELS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
WIDTHS = {"a phone": 360, "a tablet": 768, "a computer": 1280, "200% on a computer": 640}
# What a keyboard must reach. Radio buttons of one group are one stop
CAN_FOCUS = """() => { const seen = new Set(); return [...document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, [tabindex="0"]')]
  .filter(e => !e.disabled && e.checkVisibility() && (e.type !== 'radio' || !seen.has(e.name) && seen.add(e.name))).length; }"""
FOCUSED = """() => { const e = document.activeElement; if (e === document.body) return null; if (!e.dataset.stop) e.dataset.stop = String(document.querySelectorAll('[data-stop]').length + 1);
  const s = getComputedStyle(e), box = e.getBoundingClientRect(); return {stop: e.type === 'radio' ? e.name : e.dataset.stop, outline: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2, there: box.right > 0 && box.bottom > 0 && box.left < innerWidth}; }"""
CUT = """() => [...document.querySelectorAll('main *, header *, nav *, footer *')].filter(e => e.checkVisibility() && !e.closest('.skip') && e.getBoundingClientRect().width > 0
  && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1) && !e.closest('thead')).map(e => e.tagName + ' ' + e.textContent.slice(0, 40))"""


@unittest.skipUnless(sync_playwright, "Playwright is not on this computer")
class LookPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.portal = Portal()
        cls.addClassCleanup(cls.portal.close)
        cls.server = uvicorn.Server(uvicorn.Config(cls.portal.app, host="127.0.0.1", port=0, log_level="error"))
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
        cls.signed_in = {client: cls._sign_in(client) for client in ("FW1001", "FW2003", "FW1018")}

    @classmethod
    def _sign_in(cls, client):
        cls.portal.register(client)
        page = cls.browser.new_context().new_page()
        page.goto(f"{cls.address}/sign-in")
        page.fill("[name=number]", client)
        page.fill("[name=password]", RIGHT_PASSWORD)
        page.click("main button.go")
        page.fill("[name=code]", cls.portal.last_code())
        page.click("main button.go")
        for question in ("What is my account worth?", "Growth or Steady, what would you do in my place?"):
            page.goto(f"{cls.address}/ask")
            page.fill("[name=question]", question)
            page.click("form.ask button")
        return page

    def every_page(self):
        """Each kind of page, opened. The long ones with the most in them."""
        nobody = self.browser.new_context().new_page()
        for address in ("/sign-in", "/register", "/practice-phone"):
            nobody.goto(self.address + address)
            yield address, nobody
        yield from self.application(nobody)
        for client, page in self.signed_in.items():
            for address in [*practice._addresses(self.portal.arrived[client]), "/nowhere"]:
                page.goto(self.address + address)
                yield f"{client} {address}", page
        page = self.signed_in["FW1001"]
        for address, button in (("/take-money-out", "Go on"), ("/wishes", "Send the wishes form"), ("/messages", "Send the message")):  # with what is wrong
            page.goto(self.address + address)
            page.get_by_role("button", name=button).click()
            yield f"FW1001 {address} with a mistake", page
        for reads in (False, True):  # while a paper is read, and the form that it filled
            self.portal.crm.reader_works = reads
            page.goto(f"{self.address}/details/address")
            page.set_input_files("[name=paper]", {"name": "bill.png", "mimeType": "image/png", "buffer": paper("9 Harbour Row, Stonewick, SV2 6QT", "9 Harbour Row, Stonewick, SV2 6OT")})
            page.get_by_role("button", name="Send a proof of address").click()
            if reads:
                self.portal.wait(minutes=0)
                page.locator("[name=town]").wait_for(timeout=10_000)  # the page looks by itself
            yield f"FW1001 a paper, {'read' if reads else 'waiting'}", page
        page.goto(f"{self.address}/take-money-out")
        page.select_option("[name=account]", index=1)
        page.fill("[name=amount]", "1000")
        page.check("[name=told][value=no]")
        if page.locator("[name=pension_wise]").count():
            page.check("[name=pension_wise] >> nth=0")
        page.get_by_role("button", name="Go on").click()
        yield "FW1001 the page to read", page
        page.get_by_role("button", name="Get a code").click()
        yield "FW1001 the page for the code", page

    def application(self, page):
        """Two people who apply for an account, and one for an ISA with everything missing."""
        def go_on(words):
            page.get_by_role("button", name=words).click()

        def start(product, who, people):
            page.goto(f"{self.address}/apply")
            page.check(f"[name=product][value='{product}']")
            page.check(f"[name=who][value={who}]")
            go_on("Go on")
            for name, (file, data, kind) in applicants.papers(*people).items():
                page.set_input_files(f"[name={name}]", {"name": file, "mimeType": kind, "buffer": data})
        page.goto(f"{self.address}/apply")
        yield "/apply", page
        start(applicants.ISA, "one", [applicants.DANA])
        yield "/apply/papers", page
        go_on("Send the papers")
        yield "/apply/form, waiting", page
        self.portal.wait(minutes=0)
        page.locator("[name=email]").wait_for(timeout=10_000)
        go_on("Go on")
        yield "/apply/form with what is missing", page
        start(applicants.ACCOUNT, "two", [applicants.DANA, applicants.LEON])
        go_on("Send the papers")
        self.portal.wait(minutes=0)
        page.locator("[name=email]").wait_for(timeout=10_000)
        yield "/apply/form", page
        for name, value in (applicants.REST | applicants.SECOND).items():
            page.check(f"[name={name}][value='{value}']") if name in ("option", "first_kind", "prefers") else page.fill(f"[name={name}]", value)
        go_on("Go on")
        yield "/apply/check", page
        page.check("[name=sign]")
        self.portal.app.state.applying.times.clear()  # the tests of this file share one portal and one phone
        go_on("Send me the code")
        yield "/apply/code", page
        for name, code in applicants.Applying.codes(self, 2).items():
            page.fill(f"[name={name}]", code)
        go_on("Send the application")
        number = re.search(r"P\d{8}", page.inner_text("main"))[0]
        yield "/apply/received", page
        self.portal.wait(minutes=0)
        self.portal.crm.applications[number]["state"] = "Needs: Photo ID"
        page.goto(f"{self.address}/application")
        yield "/application", page
        page.fill("[name=number]", number)
        page.fill("[name=born]", applicants.DANA["date_of_birth"])
        go_on("Go on")
        yield "/application/code", page
        page.fill("[name=code]", self.portal.last_code())
        go_on("Look")
        yield "/application, the word", page

    def test_no_fault_of_level_a_or_aa(self):
        faults, count = [], 0
        for name, page in self.every_page():
            count += 1
            page.evaluate(AXE)
            found = page.evaluate("levels => axe.run(document, {runOnly: {type: 'tag', values: levels}})", LEVELS)
            self.assertGreater(len(found["passes"]), 5, name)
            faults += [f"{name}: {one['id']} {one['nodes'][0]['target']}" for one in found["violations"]]
        self.assertGreater(count, 40)
        self.assertEqual(faults, [])

    def test_axe_finds_a_fault_that_was_made_on_purpose(self):
        page = self.browser.new_context().new_page()
        page.set_content("<html lang=en><title>x</title><input><p style='color:#ccc'>pale</p></html>")
        page.evaluate(AXE)
        found = page.evaluate("levels => axe.run(document, {runOnly: {type: 'tag', values: levels}})", LEVELS)
        self.assertEqual({one["id"] for one in found["violations"]}, {"label", "color-contrast"})

    def test_the_keyboard_reaches_everything_and_shows_where_it_is(self):
        for name, page in self.every_page():
            wanted, stops = page.evaluate(CAN_FOCUS), {}
            for _ in range(2 * wanted + 5):  # a date has several stops in one box
                page.keyboard.press("Tab")
                one = page.evaluate(FOCUSED)
                if one is None:  # the end of the page. A sign-in page starts in its first box, so go round once more
                    continue
                stops[one["stop"]] = one
            self.assertEqual(len(stops), wanted, name)
            self.assertTrue(all(one["outline"] and one["there"] for one in stops.values()), f"{name} {stops}")

    def test_a_request_with_the_keyboard_only(self):
        page = self.signed_in["FW2003"]
        page.goto(f"{self.address}/ask")
        page.locator("[name=question]").focus()
        page.keyboard.type("What is my account worth?")
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        page.locator(".answer").nth(2).wait_for(timeout=10_000)

    def test_nothing_is_cut_off(self):
        for wide, pixels in WIDTHS.items():
            for page in self.signed_in.values():
                page.set_viewport_size({"width": pixels, "height": 900})
            for name, page in self.every_page():
                page.set_viewport_size({"width": pixels, "height": 900})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, f"{name} on {wide}")
                self.assertEqual(page.evaluate(CUT), [], f"{name} on {wide}")

    def test_the_sentence_about_risk_is_as_large_as_the_text(self):
        for client, page in self.signed_in.items():
            page.set_viewport_size({"width": 1280, "height": 900})
            for address in ("/options", "/accounts", "/", "/take-money-out"):
                page.goto(self.address + address)
                sizes = page.evaluate("""() => { const risk = [...document.querySelectorAll('main p')].find(p => p.textContent.startsWith('The value of investments'));
                    const s = getComputedStyle(risk), b = getComputedStyle(risk.parentElement); return [s.fontSize, s.color, b.fontSize, b.color]; }""")
                self.assertEqual(sizes[:2], sizes[2:], f"{client} {address}")
                self.assertEqual(sizes[0], "14px")

    def test_the_owners_sizes(self):
        """The sizes: {wide: (text, box to type in, the lowest button)}."""
        for wide, (letters, box, lowest) in {1280: (14, 14, 35), 360: (15, 16, 44)}.items():
            page = self.signed_in["FW1001"]
            page.set_viewport_size({"width": wide, "height": 900})
            for address in ("/messages", "/details/address", "/take-money-out"):
                page.goto(self.address + address)
                size = page.evaluate("""() => { const px = (one, what) => parseFloat(getComputedStyle(one)[what]), all = name => [...document.querySelectorAll(name)].filter(e => e.checkVisibility());
                    return [px(document.body, 'fontSize'), Math.min(...all('main input:not([type=radio]):not([type=checkbox]), main textarea, main select').map(e => px(e, 'fontSize'))),
                            Math.min(...all('main button').map(e => e.getBoundingClientRect().height))]; }""")
                self.assertEqual(size[:2], [letters, box], f"{address} at {wide}")
                self.assertGreaterEqual(size[2], lowest, f"{address} at {wide}")
        self.signed_in["FW1001"].set_viewport_size({"width": 1280, "height": 900})

    def test_the_sign_in_pages_have_the_look_of_all_tools(self):
        """The sign-in page: 14 pixels everywhere, 16 for what is typed on a phone, and boxes of 44 pixels there."""
        for wide, (box, lowest) in {1280: (14, 35), 360: (16, 44)}.items():
            page = self.browser.new_context(viewport={"width": wide, "height": 780}).new_page()
            for address in ("/sign-in", "/sign-in/code", "/register", "/register/code"):
                page.goto(self.address + address)
                page.wait_for_function("document.activeElement === document.querySelector('.leaf input')", timeout=5_000)  # the browser moves there a moment after the page is loaded
                size = page.evaluate("""() => { const px = (one, what) => parseFloat(getComputedStyle(one)[what]), all = name => [...document.querySelectorAll(name)];
                    return [px(document.body, 'fontSize'), Math.min(...all('.leaf input').map(e => px(e, 'fontSize'))), Math.min(...all('.leaf input, .go').map(e => e.getBoundingClientRect().height)),
                            getComputedStyle(document.querySelector('.leaf')).backgroundColor, document.activeElement === document.querySelector('.leaf input')]; }""")
                self.assertEqual((size[0], size[1], size[3], size[4]), (14, box, "rgb(31, 91, 63)", True), f"{address} at {wide}")
                self.assertGreaterEqual(size[2], lowest, f"{address} at {wide}")

    def test_the_password_can_be_shown(self):
        page = self.browser.new_context().new_page()
        for address in ("/sign-in", "/register/code"):
            page.goto(self.address + address)
            page.fill("[name=password]", "typed")
            page.click("button:text('Show')")
            self.assertEqual((page.locator("[name=password]").get_attribute("type"), page.inner_text("#show"), page.url), ("text", "Hide", self.address + address))
            page.click("button:text('Hide')")
            self.assertEqual(page.locator("[name=password]").get_attribute("type"), "password")

    def test_a_phone_can_put_it_on_the_home_screen(self):
        """The icon opens the sign-in page, and no program of ours stays on the phone."""
        page = self.browser.new_context().new_page()
        said = []
        page.on("console", lambda one: said.append(one.text))
        page.goto(f"{self.address}/sign-in")
        found = page.evaluate("async () => { const link = document.querySelector('link[rel=manifest]').href; return (await fetch(link)).json(); }")
        self.assertEqual((found["short_name"], found["start_url"]), ("Fernhaven", "/"))
        page.goto(self.address + found["start_url"])
        self.assertTrue(page.url.endswith("/sign-in"))
        for icon in (*(one["src"] for one in found["icons"]), page.locator("link[rel=apple-touch-icon]").get_attribute("href")):
            self.assertEqual(page.request.get(self.address + icon).headers["content-type"], "image/png")
        self.assertEqual(said, [])  # also no refusal by our own security line
        self.assertEqual(page.evaluate("async () => (await navigator.serviceWorker.getRegistrations()).length"), 0)

    def test_the_camera_can_be_chosen_for_a_paper(self):
        """A phone offers its camera when a form takes pictures by their kind. "capture" would take away the choice of a file."""
        page = self.signed_in["FW1001"]
        page.goto(f"{self.address}/messages")
        box = page.locator("[name=paper]")
        self.assertEqual((box.get_attribute("accept"), box.get_attribute("capture")), ("application/pdf,image/jpeg,image/png", None))


if __name__ == "__main__":
    unittest.main()
