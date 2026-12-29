"""The frame of every page, with the look of the company assistant in larger letters. Everything from a file or a form is made safe here
or with escape() before it reaches the browser."""
from decimal import Decimal
from html import escape
from pathlib import Path

from app.connections import PLACES
from app.rules import in_words

STATIC = Path(__file__).parent / "static"
MADE_UP = "Made-up company and data. Personal project."
# The browser itself refuses anything from another address, so nothing can come from the internet or go there
ONLY_OURS = "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self'; manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"

ICONS = '<link rel="icon" href="/static/icon-192.png"><link rel="apple-touch-icon" href="/static/icon-180.png"><link rel="manifest" href="/static/manifest.json">'
LOGO = """<div class="back" aria-hidden="true"><svg viewBox="80 40 132 180"><path class="stem" d="M92 212V96C92 66 112 48 146 48H204C204 78 184 96 152 96H122V212Z"/><path class="fern" d="M134 158C134 132 150 116 176 116H190C190 142 174 158 148 158Z"/></svg></div>
<div class="top"><svg viewBox="0 0 256 256" aria-hidden="true"><rect width="256" height="256" rx="58" fill="#1f5b3f"/><g transform="translate(-14 -2)"><path d="M92 212V96C92 66 112 48 146 48H204C204 78 184 96 152 96H122V212Z" fill="#fff"/><path d="M134 158C134 132 150 116 176 116H190C190 142 174 158 148 158Z" fill="#8fd0ae"/></g></svg><strong>Fernhaven Wealth</strong></div>"""  # from the owner's sign-in design for all tools


ABOUT = "Client portal"
SMALL_LOGO = '<svg viewBox="0 0 256 256" aria-hidden="true"><rect width="256" height="256" rx="58" fill="#1f5b3f"/><g transform="translate(-14 -2)"><path d="M92 212V96C92 66 112 48 146 48H204C204 78 184 96 152 96H122V212Z" fill="#fff"/><path d="M134 158C134 132 150 116 176 116H190C190 142 174 158 148 158Z" fill="#8fd0ae"/></g></svg>'


def page(title, body, who="", tabs=(), tab="", banner="", script=False, heading=None, news=0):
    """A page for clients: the logo and the menu stand in one line, and on a phone the menu is at the bottom. "news" counts the new messages."""
    sign_out = f'<span class="who">{escape(who)}</span><form method="post" action="/sign-out"><button class="quiet">Sign out</button></form>' if who else ""
    links = "".join(f'<a href="{address}"{" aria-current=page" if address == tab else ""}>{escape(name)}{f'<b>{news}<span class="unseen"> new</span></b>' if news and address == "/messages" else ""}</a>' for address, name in tabs)
    menu = f'<nav class="tabs" aria-label="Pages">{links}</nav>' if links else ""
    top = f'<header class="own"><strong class="brand">{SMALL_LOGO}Fernhaven Wealth</strong>{menu}{sign_out}</header>\n{banner}'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} - Fernhaven Wealth</title><link rel="stylesheet" href="/static/base.css"><link rel="stylesheet" href="/static/portal.css">{ICONS}{'<script src="/static/portal.js" defer></script>' if script else ""}</head><body>
<a class="skip" href="#main">Go to the content</a>
{top}
<main id="main">
<h1>{escape(heading or title)}</h1>
{body}</main>
<footer>{last_line()}</footer></body></html>"""


def staff_page(title, body, person="", job="", tabs=(), tab="", find="", heading=None):
    """A page for staff, in the frame that all staff tools share. base.css, staff.css, staff.js and the logo are the shared files.
    What only this tool needs stands in staff-portal.css. "find" is the address that looks for a client, for those who may."""
    notice = PLACES["portal"]["notice"]
    strip = f'<p class="strip">{escape(notice)}</p>\n' if notice else ""
    search = f'<form class="find" action="{find}" method="post"><input type="search" name="number" aria-label="Find a client by number" placeholder="Client number, such as FW1001" autocapitalize="characters" spellcheck="false"><button>Find</button></form>\n' if find else ""
    out = '<form method="post" action="/sign-out"><button class="quiet">Sign out</button></form>'
    who = f'<div class="who">{escape(person)}<span>{escape(job)}</span></div>{out}\n<button id="open" type="button" aria-expanded="false" aria-controls="pages">Menu</button>' if person else ""
    links = "".join(f'<a href="{address}"{' aria-current="page"' if address == tab else ""}>{escape(name)}</a>\n' for address, name in tabs)
    menu = f'<nav class="menu" id="pages" aria-label="Pages">{links}<div class="me"><strong>{escape(person)}</strong><br><span class="note">{escape(job)}</span>{out}</div></nav>\n' if person else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} - {ABOUT}</title><link rel="stylesheet" href="/static/base.css"><link rel="stylesheet" href="/static/staff.css"><link rel="stylesheet" href="/static/staff-portal.css"><link rel="icon" href="/static/logo-green.svg"><script src="/static/staff.js" defer></script></head><body>
<a class="skip" href="#main">Go to the content</a>
{strip}<header><a class="brand" href="/"><span class="logo"></span><span><strong>Fernhaven Wealth</strong><span>{ABOUT}</span></span></a>
{search}{who}</header>
<div class="desk{"" if person else " alone"}">
{menu}<main id="main" tabindex="-1"><h1>{escape(heading or title)}</h1>
{body}</main></div>
<footer>{MADE_UP}</footer></body></html>"""


def last_line():
    notice = PLACES["portal"]["notice"]
    return MADE_UP + (f" {escape(notice)}" if notice else "")


def password_box(label="Password", use="current-password", more=""):
    """With the button "Show", which only appears when the page can use it."""
    return f'<div class="pass"><label>{label}<input id="password" name="password" type="password" required autocomplete="{use}"{more}></label><button type="button" id="show" hidden>Show</button></div>\n'


def gate(heading, action, boxes, button, problem="", words="", below="", title="", hello="", inside="", staff=False):
    """A page before the sign-in, in the design that all tools share. sign-in.css is the shared file. What stands below the green box is only for clients, with a file of its own. "hello" stands beside the box on the first page, and "inside" below its button."""
    wrong = f'<p class="wrong" role="alert">{escape(problem)}</p>\n' if problem else ""
    leaf = f"""<form class="leaf" method="post" action="{action}">
<h1>{escape(heading)}</h1>
{wrong}{words}{boxes}<button class="go">{escape(button)}</button>
{inside}</form>"""
    main = f'<div class="hello">{hello}</div>{leaf}' if hello else f'<div class="side">{leaf}<div class="below">{below}</div></div>' if below else leaf
    return f"""<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title or f"Sign in - {heading}")}</title><link rel="stylesheet" href="/static/sign-in.css">{'<link rel="stylesheet" href="/static/sign-in-client.css">' if (below or hello) and not staff else ""}{ICONS}</head><body>
{LOGO}
<main class="gate{" first" if hello else ""}">{main}</main>
<footer class="foot">{last_line()}</footer>{'<script src="/static/sign-in.js"></script>' if 'id="password"' in boxes else ""}</body></html>"""


def table(heading, rows, label, numbers=()):
    """The cells are already safe HTML. The columns named in numbers are right-aligned. The keyboard can scroll a wide table. On a
    phone each row becomes a small list, with the heading beside each value."""
    right = [' class="n"' if place in numbers else "" for place in range(len(heading))]
    heads = "".join(f'<th scope="col"{align}>{escape(h)}</th>' for h, align in zip(heading, right))
    body = "".join("<tr>" + "".join(f'<td{align} data-label="{escape(h)}">{cell}</td>' for cell, align, h in zip(row, right, heading)) + "</tr>\n" for row in rows)
    return f'<div class="wide" tabindex="0" role="region" aria-label="{escape(label)}"><table class="list"><thead><tr>{heads}</tr></thead>\n<tbody>{body}</tbody></table></div>\n'


def facts(rows):
    """Names and values. The values are already safe HTML."""
    return '<dl class="facts">' + "".join(f"<dt>{escape(name)}</dt><dd>{value}</dd>\n" for name, value in rows) + "</dl>\n"


def said(words):
    return f"<p>{escape(words)}</p>\n"


def message(words):
    return f'<p class="message" role="alert">{escape(words)}</p>\n' if words else ""


def number(value):
    """53333.3333 becomes 53,333.3333. The digits after the point stay as they arrived."""
    return f"{Decimal(value):,}"


def sterling(value):
    """-800.00 becomes -£800.00."""
    return f"{'-' if Decimal(value) < 0 else ''}£{abs(Decimal(value)):,}"


def pounds(value):
    return f"{number(value)} pounds"


day = in_words
