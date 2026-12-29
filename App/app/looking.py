"""What the client sees, for Customer Services: the client's own pages, made by the same code from the same drawer. Nothing on them works."""
import re

from app import assistant_pages, client_pages, contact, drawer, files, pages, signing, wishes, withdrawal

FORM_PARTS = re.compile(r"<(button|input|select|textarea)\b", re.I)


class NoSuchPage(Exception):
    pass


class Looking:
    def __init__(self, database, folder, clock, switches):
        self.switches, self.clock, self.open_drawer, self.database = switches, clock, drawer.opener(folder / "portal", clock), database
        self.names = folder / "portal" / "names.json"
        self.asked, self.contact = withdrawal.Withdrawals(database, clock, None, None, None), contact.Contact(database, clock, None, None)
        self.wishes = wishes.Wishes(database, clock, self.contact)

    def exists(self, client):
        return client in (files.read(self.names) or {})

    def drawer(self, client):
        return self.open_drawer(signing.Session(client))

    def page(self, client, address):
        """Title and body of one page of this client. Raises drawer.NotNow or NoSuchPage."""
        session, today = signing.Session(client), self.clock().date()
        found = self.contact.with_new_ones(session, self.asked.with_new_ones(session, self.open_drawer(session)))
        part, _, number = address.strip("/").partition("/")
        if part == "accounts" and number:
            one = self._in(found["accounts"], "account", number)
            title, body = one["product"], client_pages.account(found, one, today)
        elif part == "requests" and number:
            one = self._in(found["requests"], "number", number)
            title, body = f"Request {number}", client_pages.request(found, one, today, self.asked.asked_to_stop(session, number))
        else:
            money = ("My money", lambda: client_pages.accounts(found, today))
            made = {"": ("Home", lambda: client_pages.home(found, today, self.contact.unread(session, found), bool(self.wishes.last(session))) + assistant_pages.box(today, self.switches)), "accounts": money, "requests": money,
                    "take-money-out": ("Take money out", lambda: client_pages.take_money(found, {}, today)),
                    "messages": ("Messages", lambda: client_pages.messages(found, "", today, contact.told(self.database, client, found, self.clock()), papers=self.contact.papers(session), quick=assistant_pages.READY.items())),
                    "details": ("My details", lambda: client_pages.details(found, signing.visits(self.database, session, self.clock()), today, self.contact.open_changes(session, found), (self.wishes.last(session) or {}).get("day")))}
            if number or part not in made:
                raise NoSuchPage
            title, body = made[part][0], made[part][1]()
        return title, _nothing_works(body, client)

    @staticmethod
    def _in(part, name, number):
        for one in part:
            if one[name] == number:
                return one
        raise NoSuchPage


def _nothing_works(body, client):
    """Forms become plain boxes, buttons and fields are switched off, and links lead only to other pages of this view."""
    body = re.sub(r"<form\b[^>]*>", '<div class="small">', body).replace("</form>", "</div>")
    body = FORM_PARTS.sub(r"<\1 disabled", body)
    shown = r"accounts|requests|take-money-out|messages(?=\")|details(?=\")"
    body = re.sub(rf'href="/(?=(?:{shown}))', f'href="/clients/{client}/sees/', body)
    return re.sub(r'<a\b[^>]*href="/(?!clients/)[^"]*"[^>]*>(.*?)</a>', r"\1", body)


def tabs(client):
    return "".join(f'<li><a href="/clients/{client}/sees/{address}">{pages.escape(name)}</a></li>' for address, name in
                   (("", "Home"), ("accounts", "My money"), ("messages", "Messages"), ("details", "My details")))
