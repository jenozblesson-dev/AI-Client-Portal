"""What a client sees of the own drawer. Each function gets one drawer and nothing else, so it cannot show anything of another client."""
from decimal import Decimal
from html import escape

from app import withdrawal
from app.allowed import BANK_ACCOUNT, CHARGE, CHARGE_BACK, OPTIONS
from app.pages import day, facts, message, number, pounds, said, sterling, table
from app.rules import fill, rule, text

OPEN_STEPS = ("Received", "Being checked", "Approved", "Came back")

SOME = 3  # papers that stand on "Messages" itself
PAPERS = "application/pdf,image/jpeg,image/png"  # by their kind, so that a phone offers its camera as well

def greeting(drawer, now):
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    return f"Good {part}, {drawer['for']}."


def risk(today):
    return said(text("value_risk", today))


def account_link(account):
    return f'<a href="/accounts/{account["account"]}">{escape(account["product"])}</a>'


def account_list(drawer, today):
    if not drawer["accounts"]:
        return said(text("nothing_there", today))
    rows = [[account_link(one), one["account"], escape(one["option"] or ""), "" if withdrawal.waits(one) else day(one["price_day"]), escape(text("account_waiting", today)) if withdrawal.waits(one) else sterling(one["total"])]
            for one in drawer["accounts"]]
    return table(["Account", "Number", "Option", "Price of", "Value"], rows, "Your accounts", {4})


def request_list(drawer, today, only_open=False):
    asked = [one for one in drawer["requests"] if not only_open or one["step"] in OPEN_STEPS]
    if not asked:
        return said(text("nothing_there", today))
    rows = [[f'<a href="/requests/{one["number"]}">{one["number"]}</a>', day(one["asked_on"]), sterling(one["asked"]), escape(one["step"])]
            for one in sorted(asked, key=lambda one: (one["asked_on"], one["number"]), reverse=True)]
    return table(["Request", "Asked on", "Amount", "Step"], rows, "Your requests", {2})


def _open_accounts(drawer):
    return [one for one in drawer["accounts"] if not withdrawal.waits(one)]


def has_pension(drawer):
    return any(one["product"] == withdrawal.PENSION for one in _open_accounts(drawer))


def yearly_cost(account, today):
    """The yearly charge on today's value, each part of it at its own percentage."""
    shares = rule("yearly_pension_isa" if account["product"] != "Investment Account" else "yearly_investment", today)
    value, cost, begins = Decimal(account["total"]), Decimal(0), 0
    for share, ends in zip(shares, (100_000, 500_000, None)):
        part = max(Decimal(0), (value if ends is None else min(value, ends)) - begins)
        cost, begins = cost + part * Decimal(str(share)) / 100, ends
    return cost


def _value_before(account, today):
    return said(text("value_then", today, day=day(account["values"][0]["day"]), amount=number(account["values"][0]["total"]))) if account["values"] else ""


def _value(account, today):
    """The green panel of one account on the home page."""
    if withdrawal.waits(account):
        return f'<section class="green"><h2>{escape(account["product"])}</h2>\n{said(text("account_waiting", today))}</section>\n'
    return f"""<section class="green"><h2>{escape(account["product"])}</h2>
<p class="note">Price of {day(account["price_day"])}</p>
<p class="worth">{sterling(account["total"])}</p>
{_value_before(account, today)}<ul class="bar"><li><a class="button light" href="/take-money-out">Take money out</a></li><li><a class="button line" href="/accounts">See my money</a></li></ul>
{risk(today)}</section>
"""


def _steps(one, bank=None):
    """The four steps of a request, with the one where it is. Nothing for a request that came back or ended."""
    names = ["Received", "We check it, and may call you", "Approved", f"Paid to your account ending {bank['last4']}" if bank else "Paid to your bank account"]
    at = {"Received": 0, "Being checked": 1, "Approved": 2, "Paid": 3}.get(one["step"])
    return "" if at is None else '<ol class="way">' + "".join(f"<li{' class=done' if place < at else ''}{' class=now aria-current=\"step\"' if place == at else ''}>{escape(name)}</li>\n" for place, name in enumerate(names)) + "</ol>\n"


def _needs_bank(one):
    return BANK_ACCOUNT in one.get("needed", ())  # an older drawer has no such field


def needed(one, today):
    """What we need from the client before we can pay."""
    return f'<p class="needed">{escape(text("bank_needed", today))}</p>\n' if _needs_bank(one) else ""


def _way(drawer, one, today):
    """How far an open request is. The words for a late request are the same for every client."""
    aim, steps = day(one["aim"]), _steps(one, drawer["bank"])
    words = text("request_back", today) if not steps else text("request_late" if one["late"] else "request_aim", today, aim=aim)
    return f"""<section><h2>You asked for {sterling(one["asked"])}</h2>
{said(words)}{needed(one, today)}{steps}<p><a href="/requests/{one["number"]}">Open request {one["number"]}</a></p></section>
"""


def _invested(account, today):
    """The share in companies as a bar. The words beside it say the same."""
    if account["option"] not in OPTIONS:
        return ""
    place = OPTIONS.index(account["option"])
    share = rule("company_shares", today)[place]
    return f"""<section><h2>How it is invested</h2>
<svg class="share" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true"><rect class="rest" width="100" height="6"/><rect class="companies" width="{share}" height="6"/></svg>
<ul class="key"><li class="companies">Company shares, about {fill(f"{{company_shares.{place + 1}}}%", today)}</li><li class="rest">Everything else</li></ul>
{said(text("option_yours", today, option=account["option"]))}<p><a href="/options">Compare the options</a></p></section>
"""


def _cost(accounts, today):
    year = sum((yearly_cost(one, today) for one in accounts), Decimal(0))
    if year < 12:
        return ""
    return f"""<section><h2>What it costs you</h2>
<p class="much">About £{year / 12:,.0f} a month</p>
{said(text("cost_year", today, amount=f"{year:,.0f}"))}<p><a href="/ask?ready=how">How our charges work</a></p></section>
"""


def _happened(drawer, today, accounts, most=None):
    """Payments, charges, earlier values, and the requests that ended without a payment, the newest first."""
    ours, linked = {one["account"]: one["product"] for one in accounts}, {move["request"] for move in drawer["movements"]}
    several = len(ours) > 1

    def name(account, words):
        return words + (f"<br>{escape(ours[account])}" if several else "")
    lines = []
    for move in drawer["movements"]:
        if move["account"] in ours:
            kind = move["kind"].removeprefix(CHARGE).capitalize() if move["kind"].startswith(CHARGE) else move["kind"]
            link = f'<br>Request {request_link(drawer, move)}' if move["request"] else ""
            lines.append((move["day"], f"<div>{name(move['account'], movement(drawer, move, kind, today) + link)}</div>", sterling(move["amount"])))
    lines += [(old["day"], f"<div>{name(one['account'], 'Value of the account')}</div>", sterling(old["total"])) for one in accounts for old in one["values"]]
    lines += [(one["asked_on"], f'<div>Money out: {escape(one["step"].lower())}<br><a href="/requests/{one["number"]}">Request {one["number"]}</a></div>', sterling(one["asked"]))
              for one in drawer["requests"] if one["step"] not in OPEN_STEPS and one["number"] not in linked]
    rows = [[day(at), words, amount] for at, words, amount in sorted(lines, key=lambda line: line[0], reverse=True)[:most]]
    return table(["Day", "What", "Amount"], rows, "What happened", {2}) if rows else said(text("nothing_there", today))


def _to_do(drawer, today, unread, wishes_sent):
    items = []
    if unread:
        last = [one for one in drawer["messages"] if one["from"] == "us"][-1]
        items.append((f"Message of {day(last['day'])}", "", "/messages", "Read"))
    waits = next((one for one in drawer["requests"] if _needs_bank(one)), None)
    if waits:
        items.append(("Give us your bank details", text("todo_bank", today), f"/requests/{waits['number']}", "See how"))
    items += [(f"Send us: {one['kind']}", f"Since {day(one['since'])}", "/messages", "Send a paper") for one in drawer["papers_needed"]]
    if has_pension(drawer) and not wishes_sent:
        items.append(("Say who should get your pension when you die", text("todo_wishes", today), "/wishes", "Fill in"))
    if not items:
        return "<section><h2>For you to do</h2>\n" + said(text("todo_nothing", today)) + "</section>\n"
    rows = "".join(f'<li><div><strong>{escape(what)}</strong>{f"<p>{escape(more)}</p>" if more else ""}</div><a class="button quiet" href="{address}">{button}</a></li>\n' for what, more, address, button in items)
    return f'<section><h2>For you to do</h2>\n<ul class="todo">{rows}</ul></section>\n'


def home(drawer, today, unread=0, wishes_sent=True):
    """Everything at a glance: the value, the open request, how it is invested, what it costs, and what is to do."""
    accounts, usable = drawer["accounts"], _open_accounts(drawer)
    asked = sorted((one for one in drawer["requests"] if one["step"] in OPEN_STEPS), key=lambda one: (one["asked_on"], one["number"]), reverse=True)
    values = "".join(_value(one, today) for one in accounts) or f'<section class="green"><h2>Your accounts</h2>\n{said(text("nothing_there", today))}</section>\n'
    beside = "".join(_way(drawer, one, today) for one in asked) or f'<section><h2>What happened last</h2>\n{_happened(drawer, today, usable, 4)}<p><a href="/accounts">See everything</a></p></section>\n'
    invested = "".join(_invested(one, today) for one in usable[:1]) if len({one["option"] for one in usable}) == 1 else ""
    return f"""<div class="top"><div>{values}</div>
<div>{beside}</div></div>
<div class="three">{invested}{_cost(usable, today)}{_to_do(drawer, today, unread, wishes_sent)}</div>
"""


def more_links(drawer):
    links = [("/summary", "My summary"), ("/documents", "My documents"), ("/options", "Compare the options"), *([("/wishes", "Wishes form")] if has_pension(drawer) else [])]
    return '<ul class="bar">' + "".join(f'<li><a class="button quiet" href="{address}">{name}</a></li>' for address, name in links) + "</ul>\n"


def _one_account(one, today):
    if withdrawal.waits(one):
        return f'<section><h2>{escape(one["product"])}</h2>\n<p class="note">{one["account"]}</p>\n{said(text("account_waiting", today))}</section>\n'
    return f"""<section><h2>{escape(one["product"])}</h2>
<p class="note">{one["account"]}, price of {day(one["price_day"])}</p>
<p class="worth">{sterling(one["total"])}</p>
{risk(today)}<p><a href="/accounts/{one["account"]}">Units, price and charges</a></p>
<div class="pair">{_invested(one, today)}{_cost([one], today)}</div></section>
"""


def take_money(drawer, typed, today, problem="", words=""):
    """The page "Take money out": the form, with the accounts beside it."""
    return f"""<div class="money"><section class="green take">{words}{withdrawal_form(drawer, typed, today, problem)}</section>
<div>{"".join(_one_account(one, today) for one in _open_accounts(drawer))}</div></div>
"""


def accounts(drawer, today, typed=None, words=""):
    """The accounts, what comes and what happened, with "Take money out" beside it."""
    usable = _open_accounts(drawer)
    known = {one["account"] for one in drawer["accounts"]}
    closed = sorted((move for move in drawer["movements"] if move["account"] not in known), key=lambda move: move["day"], reverse=True)
    rows = [[day(move["day"]), move["account"], movement(drawer, move, move["kind"], today), request_link(drawer, move), sterling(move["amount"])] for move in closed]
    coming = [[f"By {day(one['aim'])}" if not one["late"] else "Late", f'<div>Money out: {escape(one["step"].lower())}<br><a href="/requests/{one["number"]}">Request {one["number"]}</a></div>', sterling(one["asked"])]
              for one in sorted(drawer["requests"], key=lambda one: one["aim"]) if one["step"] in OPEN_STEPS]
    young = usable and all(one["product"] == withdrawal.PENSION for one in usable) and not (drawer["pension"] or {}).get("old_enough")
    take = f'<section class="green take"><h2>Take money out</h2>\n{said(text("pension_too_young", today))}</section>\n' if young else f'<section class="green take"><h2>Take money out</h2>\n{words}{withdrawal_form(drawer, typed or {}, today)}</section>\n' if usable else ""
    return f"""<div class="money"><div>{"".join(_one_account(one, today) for one in drawer["accounts"]) or said(text("nothing_there", today))}
<h2>What happened, and what comes</h2>
{"<h3>Coming</h3>" + chr(10) + table(["Day", "What", "Amount"], coming, "Coming", {2}) if coming else ""}<h3>So far</h3>
{_happened(drawer, today, usable)}{said(text("older_records", today))}{more_links(drawer)}</div>
<div>{take}</div></div>
""" + ("<h2>Closed accounts</h2>\n" + table(["Day", "Account", "What", "Request", "Amount"], rows, "Closed accounts", {4}) if rows else "")


def movement(drawer, move, name, today):
    """A line for which Customer Services confirmed a possible mistake of ours has one more sentence."""
    looked_at = any((line["account"], line["day"], line["kind"], line["amount"]) == (move["account"], move["day"], move["kind"], move["amount"]) for line in drawer["checking"])
    return escape(name) + (f'<br>{escape(text("line_checking", today))}' if looked_at else "")


def why(move):
    """Asks the assistant about this charge."""
    question = f"Why did you {'take' if move['kind'].startswith(CHARGE) else 'give back'} {pounds(move['amount'].lstrip('-'))} for {move['kind'].partition(': ')[2]} on {day(move['day'])}?"
    return f'<form method="post" action="/ask"><input type="hidden" name="question" value="{escape(question)}"><button class="quiet">Why?</button></form>'


def request_link(drawer, move):
    """Only a request that is in this drawer has a page."""
    if move["request"] not in {one["number"] for one in drawer["requests"]}:
        return move["request"] or ""
    return f'<a href="/requests/{move["request"]}">{move["request"]}</a>'


def account(drawer, one, today):
    """One account: the value and how it is made up, payments, charges, and from which day on the records start."""
    if withdrawal.waits(one):
        return facts([("Account number", one["account"])]) + said(text("account_waiting", today))
    rows = [("Account number", one["account"]), ("Investment option", escape(one["option"] or "None")), ("Opened on", day(one["opened"])),
            ("Units", number(one["units"])), ("Price of one unit", f"{sterling(one['price'])}, price of {day(one['price_day'])}"), ("Invested", sterling(one["invested"]))]
    if float(one["cash"]):
        rows.append(("Cash", f"{sterling(one['cash'])}<br>{escape(text('cash_line', today))}"))
    rows += [("Total", f"<strong>{sterling(one['total'])}</strong>")]
    rows += [(f"Total on {day(old['day'])}", sterling(old["total"])) for old in one["values"]]
    moved = sorted((move for move in drawer["movements"] if move["account"] == one["account"]), key=lambda move: move["day"], reverse=True)
    charges = [move for move in moved if move["kind"].startswith((CHARGE, CHARGE_BACK))]
    payments = [move for move in moved if move not in charges]
    html = f'<p class="worth">{sterling(one["total"])}</p>\n<p class="note">Price of {day(one["price_day"])}</p>\n{risk(today)}' + facts(rows)
    html += "<h2>Payments in and out</h2>\n" + (table(["Day", "What", "Request", "Amount"], [[
        day(move["day"]), movement(drawer, move, move["kind"], today), request_link(drawer, move), sterling(move["amount"])] for move in payments],
        "Payments in and out", {3}) if payments else said(text("nothing_there", today)))
    html += "<h2>Charges</h2>\n" + (table(["Day", "What", "Amount", ""], [[day(move["day"]), movement(drawer, move, move["kind"].removeprefix(CHARGE).capitalize(), today), sterling(move["amount"]), why(move)] for move in charges],
                                          "Charges", {2}) if charges else said(text("nothing_there", today)))
    return html + said(text("older_records", today))


def request(drawer, one, today, asked_to_stop=False):
    """The words for a late request are the same for every client. The reason is not here, because it never arrives."""
    aim = day(one["aim"])
    if one["step"] == "Paid":
        words = text("request_paid", today, amount=number(one["paid"] or one["asked"]), day=day(one["paid_on"] or one["aim"]))
    elif one["step"] in ("Came back", "Ended"):
        words = text("request_back" if one["step"] == "Came back" else "request_ended", today)
    else:
        words = text("request_late" if one["late"] else "request_aim", today, aim=aim)
    rows = [("Asked on", day(one["asked_on"])), ("Account", next((account_link(account) for account in drawer["accounts"] if account["account"] == one["account"]), one["account"])),
            ("Amount asked for", sterling(one["asked"])), ("Same-day payment", "Yes" if one["same_day"] else "No"), ("We aimed for" if one["step"] == "Paid" or one["late"] else "We aim for", aim)]
    if one["step"] == "Paid" and one["paid"]:
        rows.append(("Amount paid", sterling(one["paid"])))
        if one["tax"]:
            rows.append(("Tax taken", sterling(one["tax"])))
    stop = ""
    if one["step"] in withdrawal.STOPPABLE:
        stop = said(text("message_received", today)) if asked_to_stop else f'<form method="post" action="/requests/{one["number"]}/stop"><button class="quiet">I changed my mind</button></form>\n'
    return f'<p class="step">{escape(one["step"])}</p>\n{said(words)}{needed(one, today)}<div class="money"><div>{facts(rows)}{stop}</div>\n<div>{_steps(one)}</div></div>\n'


def details(drawer, visits, today, waiting=(), wishes_sent=None):
    """Always the old details, until the CRM sends new ones. "waiting" names the fields for which a change was asked, "wishes_sent" is the day of the last wishes form."""
    contact = drawer["contact"]

    def held(field, name):
        note = f'<br>{escape(text("detail_change", today))}' if field in waiting else ""
        return f'{escape(contact[field])}{note}<br><a href="/details/{field}">Change my {name}</a>'
    rows = [("Account holder" if len(drawer["holders"]) == 1 else "Account holders", escape(" and ".join(drawer["holders"]))), ("Email address", held("email", "email address")),
            ("Phone number", held("phone", "phone number")), ("Address", held("address", "address")), ("Bank account", bank_account(drawer, today))]
    signed_in = "".join(f"<li>{day(at)}, {at[11:16]}</li>" for at in visits)
    wishes = ""
    if has_pension(drawer):
        state = f'<p>Sent on {day(wishes_sent)}</p>\n<p><a href="/wishes/mine">My wishes</a></p>\n' if wishes_sent else said(text("todo_wishes", today))
        wishes = f'<section><h2>Who gets your pension when you die</h2>\n{state}<p><a class="button" href="/wishes">{"Send a new one" if wishes_sent else "Fill in the wishes form"}</a></p></section>\n'
    return f"""<div class="money"><div>{said(text("details_held", today))}{facts(rows)}</div>
<div class="side">{wishes}<section><h2>Password</h2>
<p><a class="button quiet" href="/register?new=yes">Choose a new password</a></p></section>
<section><h2>Your sign-ins</h2>
<ul class="visits">{signed_in}</ul></section></div></div>
"""


def messages(drawer, typed, today, told, problem="", paper_words="", words="", papers=(), quick=()):
    """Messages, the oldest first, with the ready answers, and papers beside them. After an own message without an answer the text "told" stands there."""
    talk = "".join(f'<li class="{"ours" if one["from"] == "us" else "yours"}"><strong>{"Fernhaven Wealth" if one["from"] == "us" else "You"}, {day(one["day"])}</strong><p>{escape(one["words"])}</p></li>\n' for one in drawer["messages"])
    talk = f'<ul class="talk">{talk}</ul>\n' if talk else said(text("nothing_there", today))
    if drawer["messages"] and drawer["messages"][-1]["from"] == "client":
        talk += said(text(told, today))
    needed = facts([(one["kind"], f"Since {day(one['since'])}") for one in drawer["papers_needed"]]) if drawer["papers_needed"] else said(text("nothing_there", today))
    mine = "".join(f"<li>{day(one['day'])}, {escape(one['name'])}</li>\n" for one in papers[:SOME])
    complaint = '<li><a class="button quiet" href="/complaint">My complaint</a></li>' if drawer.get("complaints") else ""
    return f"""<div class="money"><div>{message(problem)}{talk}{words}<form method="post" action="/messages" class="small" data-keep="/messages/keep">
<p><label>Your message<textarea name="words" rows="5">{escape(typed)}</textarea></label></p>
<button>Send the message</button></form>
<h2>Quick answers</h2>
<ul class="bar">{"".join(f'<li><a class="button quiet" href="/ask?ready={name}">{ready}</a></li>' for name, ready in quick)}</ul>
</div>
<div class="side"><section><h2>Papers we need</h2>
{needed}</section><section><h2>Send a paper</h2>
{message(paper_words)}{said(text("paper_help", today))}<form method="post" action="/messages/paper" enctype="multipart/form-data" class="small">
<p><label>Paper<input type="file" name="paper" accept="{PAPERS}" required></label></p>
<button>Send the paper</button></form>
{f"<h3>Papers I sent</h3>{chr(10)}<ul>{mine}</ul>{chr(10)}" if mine else ""}<p><a href="/messages/papers">Papers I sent</a></p></section>
<section><h2>From us</h2>
<ul class="bar"><li><a class="button quiet" href="/documents">My documents</a></li><li><a class="button quiet" href="/summary">My summary</a></li>{complaint}</ul></section></div></div>
"""


def choice(name, options, typed):
    """Radio buttons. None is chosen before the client chose."""
    return "".join(f'<label class="tick"><input type="radio" name="{name}" value="{escape(value)}"{" checked" if typed.get(name) == value else ""}>{escape(words)}</label>\n' for value, words in options)


def withdrawal_form(drawer, typed, today, problem=""):
    """The first page of "Take money out". It has no box for a bank account and none for free words."""
    usable = _open_accounts(drawer)
    choices = "".join(f'<option value="{one["account"]}"{" selected" if typed.get("account") == one["account"] or len(usable) == 1 else ""}>{escape(one["product"])}, {one["account"]}, {sterling(one["total"])}</option>'
                      for one in usable)
    wise = ""
    if withdrawal.first_from_pension(drawer):
        wise = f'<fieldset><legend>Pension Wise</legend>{said(text("wise_offer", today))}{choice("pension_wise", [(answer, answer) for answer in withdrawal.WISE], typed)}</fieldset>\n'
    return f"""{message(problem)}<form method="post" action="/take-money-out" class="small" data-keep="/take-money-out/keep">
<p><label>Account<select name="account"><option value="">Choose an account</option>{choices}</select></label></p>
<p><label>Amount in pounds<input name="amount" inputmode="decimal" autocomplete="off" value="{escape(typed.get("amount", ""))}"></label></p>
<p><label class="tick"><input type="checkbox" name="everything" value="yes"{" checked" if typed.get("everything") == "yes" else ""}>Everything in this account</label></p>
<fieldset><legend>Same-day payment</legend>{choice("same_day", [("", "No"), ("yes", "Yes")], {"same_day": typed.get("same_day", "")})}</fieldset>
{wise}<fieldset><legend>{escape(text("scam_question", today))}</legend>{choice(withdrawal.SCAM, [("no", "No"), ("yes", "Yes")], {})}</fieldset>
{said(text("form_bank", today, **drawer["bank"]) if drawer["bank"] else text("bank_none", today))}{risk(today)}<button>Go on</button></form>
"""


def bank_account(drawer, today):
    bank = drawer["bank"]
    return f"{escape(bank['name'])}, ending {bank['last4']}" if bank else escape(text("bank_none", today))


def withdrawal_check(drawer, asked, estimate, today):
    """The page to read before a code is asked for. All sums come from core admin."""
    account = next(one for one in drawer["accounts"] if one["account"] == asked["account"])
    pension = account["product"] == withdrawal.PENSION
    rows = [("Account", f"{escape(account['product'])}, {account['account']}"), ("You ask for", "Everything in this account" if asked["amount"] == "everything" else sterling(asked["amount"]))]
    rows += [(charge["kind"].capitalize() + (f", up to {day(charge['until'])}" if charge["until"] else ""), sterling(charge["amount"])) for charge in estimate["charges"]]
    if asked["amount"] == "everything":
        rows.append(("After charges", sterling(estimate["before_tax"])))
    known = estimate["tax"] is not None and estimate["for_client"] is not None
    if pension and known:
        rows.append(("Tax", sterling(estimate["tax"])))
    if known:
        rows.append(("You get", f"<strong>{sterling(estimate['for_client'])}</strong>"))
    rows += [("Same-day payment", "Yes" if asked["same_day"] else "No"), ("We aim for", day(estimate["aim"])),
             ("Bank account", bank_account(drawer, today))]
    if asked["pension_wise"]:
        rows.append(("Pension Wise", escape(asked["pension_wise"])))
    return said(text("form_check", today)) + facts(rows) + ("" if known and not pension else said(text("tax_estimate" if known else "tax_later", today))) + (said(text("joint_agree", today)) if asked["other_holder_must_agree"] else "") + risk(today)
