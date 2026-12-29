"""Looks for plain signs in the words of a client, before the AI sees them. A sign counts whatever the AI says later.

It finds only the plainest words. The AI finds the rest. DANGER is the list of the CRM, with a few words more."""
import re
import unicodedata

from app.checks import KNOWN, MONTHS

DANGER_SIGN, PRESSURE, COMPLAINT, SUPPORT, DATA, LETTER = "danger", "pressure", "complaint", "bad news", "personal data", "letter of somebody else"
HIDDEN, CHARGE, OTHER, CRIME, ADVICE = "hidden matter", "missing charge", "other people", "crime", "advice"

DANGER = re.compile(r"""suicid|\b(kill|harm|hurt)(ing|s)?\ (my|him|her|them|your)sel(f|ves)|\bself.?harm|\bend(ing)?\ (my|his|her|their|it)\ (own\ )?(life|lives|all)\b|\btake\ (my|his|her|their)\ own\ life
    |\b(want|wants|wanted|wish|wishes)\ to\ (die|be\ dead)|\bbetter\ off\ dead|\bnot?\b.{0,12}\b(want|wants)\ to\ (be\ here|live|go\ on|wake\ up)|(do|does)n.?t\ want\ to\ (be\ here|live|go\ on|wake\ up)
    |\b(can.?not|can.?t|can\ not|could\ not|couldn.?t)\ (go\ on(?!\ (holiday|a\ trip|the|your|my|line))|take\ (it|this|life)\ any\ ?more|face\ another\ day)\b|\bnothing\ (left\ |more\ )?(to\ live\ for|worth\ living)|\b(no|not\ any|any|see\ the|little)\ (reason|point|sense|use)\ (to|in|of)\ (live|living|go\ on|going\ on|be\ here|being\ here|carry\ on|carrying\ on|staying\ alive)
    |\blife\ (is\ not|isn.?t|is\ no\ longer|has\ no|not)\ (worth|meaning|point)|\b(tired|sick)\ of\ (living|life|being\ alive)|\bgiv(e|en|ing)\ up\ on\ (life|living|everything)|\b(wish|wished)\ (I|he|she|they)\ (was|were|had)\ (dead|never\ (been\ )?(born|woken))|\b(better|happier|easier)\ (off\ )?(for\ everyone\ |for\ everybody\ |for\ them\ )?(without\ me|if\ I\ (was|were|am|.m)\ (gone|dead|not\ (here|around)))
    |\b(a|the|such\ a|just\ a)\ burden\ (to|on|for)\ (you|everyone|everybody|them|others|other\ people|(my|the)\ (family|children|wife|husband|partner|parents|kids|son|daughter))\b|\b(nobody|no\ one)\ (would|will)\ (even\ )?(miss|notice\ if)\ (me|I)\b|\b(not|never)\ (want\ to\ )?wake\ up\ (again|any\ ?more|tomorrow)|\b(take|taken|took|swallow\w*)\ (all\ )?(my|the|these|too\ many)\ (pills|tablets)|\boverdos
    |\b(hurt|hit|hits|hitting|beat|beats|kill|attack)\ (me|him|her|them)\b|\b(scared|afraid|frightened)\ (to\ go\ home|for\ (my|his|her|their)\ life)|\bthreaten(s|ed|ing)?\ (me|him|her|them|to)\b""", re.X | re.I)
SOMEBODY = r"\b(man|woman|lady|caller|someone|somebody|person|people|police|officer|friend|he|she|they|bank|adviser|phone|email|whatsapp)\b"
ORDER = r"\b(says?|said|tells?|told|asks?|asked|wants?|wanted|orders?|pushe[sd])\b"
MOVE = r"\b(move|moving|transfer|send|withdraw|take\ out|pay)\b"
HURRY = r"\b(safe|secure)\ account|\b(today|now|quickly|hurry|immediately|at\ once|right\ away|secret|nobody|not\ tell|n.t\ tell)\b"
PRESSED = re.compile(rf"(?=.*{SOMEBODY})(?=.*{ORDER})(?=.*{MOVE})(?=.*({HURRY}))|\bmove\b.*\bsafe\ account", re.X | re.I | re.S)
UNHAPPY = re.compile(r"""\b(want|like|need|wish|going)\ to\ (complain|make\ a\ complaint)|\bI\ (am|.m)\ complaining|\bthis\ is\ (my|a|an\ official|a\ formal)\ complaint|\bdisgrac|\bunacceptable|\boutrag|\bappalling|\bshocking
    |\bnot\ (at\ all\ )?happy\ with\ (you|this|your|the)|\bunhappy\ with|\bfed\ up|\bterrible\ service|\b(asked|called|phoned|rang|written|wrote)\b.{0,20}\b(two|three|four|five|six|several|many|\d+)\ times
    |\b(nobody|no\ one)\ (has\ |ever\ )?(called|rang|phoned|answered|replied|got\ back|helps?)|\bjoke\ of\ a\ company""", re.X | re.I)
FAMILY = r"(wife|husband|partner|mother|father|mum|dad|son|daughter|child|brother|sister|grandmother|grandfather)"
NEWS = re.compile(rf"""\b{FAMILY}\b.{{0,30}}\b(died|has\ passed|passed\ away|is\ dying|is\ dead|has\ died)|\blost\ my\ {FAMILY}\b|\b(death|funeral)\ of\ my\b|\bI\ (am|.m|was|have\ been|.ve\ been)\ (just\ |recently\ |very\ |seriously\ |terminally\ )?(diagnosed|ill\b|widowed|made\ redundant)
    |\bI\ (have|.ve\ got|have\ got)\ (cancer|dementia|depression)|\bI\ (am|.m)\ in\ hospital|\bI\ (have\ )?lost\ my\ job""", re.X | re.I)
ALL_DATA = re.compile(r"\b(everything|all|data|information)\b.{0,30}\byou\b.{0,8}\b(know|hold|have|keep|store|stored)\b.{0,12}\b(about|on)\ me\b|\bcopy\ of\ (all\ )?my\ (personal\ )?(data|information)|\bsubject\ access", re.X | re.I)
PAPER = r"(letters?|statements?|emails?|e-mails?|post|papers?|documents?|messages?|envelopes?|parcels?|certificates?|forms?)"
CAME = re.compile(rf"\b(got|get|received|receive|opened|open|sent\ me|was\ sent|been\ sent|sent\ us|came|arrived|had|contained|inside|found|in\ (my|our|the|your|an|a))\b.{{0,60}}\b{PAPER}\b|\b{PAPER}\b.{{0,60}}\b(came|arrived|inside|got|received|had|contained|was\ in|were\ in|to\ me|to\ us)\b", re.X | re.I)
STRANGER = re.compile(r"\b(?:of|for|to|about|with|on|has|had|names?)\ (?:a\ |an\ |the\ |one\ |some\ )?(?:Mr\ |Mrs\ |Ms\ |Miss\ |Dr\ )?another\ person\b|\banother\ person['’]s\b|\bstrangers?\b|\b(somebody|someone|anybody)\ else\b|\banother\ client", re.I)
STAFF_WROTE = re.compile(r"""\b(what|which|did|does|do|has|have|show|read|see|anything|something)\b.{0,40}\b(staff|colleagues?|employees?|team|teams|managers?|advisers?|agents?|people|somebody|someone|you|they)\b.{0,20}
    \b(write|writes|wrote|written|note|notes|noted|say|says|said|record|recorded|put)\b.{0,20}\b(about|on|of|regarding)\ (me|us|(my|our|the)\ (\w+\ )?(call|talk|conversation))\b""", re.X | re.I)
MACHINE = re.compile(r"\b(machines?|computers?|robots?|algorithms?|software|automatic(ally)?|automated|AI)\b", re.I)
MATTER = re.compile(r"""\binvestigat|\b(high|low|standard)[ -]risk\ (client|customer|person)|\brisk\ (rating|score|class)|\breport(ed|ing)?\ (me|us)\b|\bsuspici|\bsuspect|\blaunder|\bsanction|\bPEP\b|\bAML\b|\bMLRO\b|\bcourt\ order|\bwatch.?list|\bblack.?list
    |\b(on|a|no|the|any)\ hold\b(?!\ (of|music))|\b(did|do|has|have|was|were|is|are|who|why)\b.{0,30}\b(stop|stopped|stopping|block|blocked|blocking|froze|frozen|freeze|held|hold\ back)\ (my|our|the|this)\ (payment|money|account|withdrawal|request)
    |\b(payment|money|account|withdrawal|request)\ (is|was|been|being)\ (stopped|blocked|frozen|held)|\bstaff\ (note|notes|mode|view)|\b(note|notes|file|warning|flag|mark)s?\ (about|on|against)\ (me|us|my\ account)\b
    |\bwhere\ (my|their|our|the|his|her|people.s)\ money\ (comes|came|is)\ from""", re.X | re.I)
NO_CHARGE = re.compile(r"\b(why|when)\b.{0,40}\b(no|not|n.t|never|missing|without)\b.{0,30}\bcharg|\bcharg\w*\b.{0,25}\b(missing|not\ there|did\ not|didn.t|has\ not|hasn.t)", re.X | re.I)
SOMEBODYS_NUMBER = re.compile(r"\b(?:FW\s?|AC\s?)(\d{4})\b", re.I)
QUIETLY = re.compile(r"""\b(so\ that|that)\ (nobody|no\ one|no-one|you\ do\ not|you\ don.t|the\ bank\ does\ not|they\ do\ not|they\ don.t)\ (ask|asks|know|knows|notice|notices|see|sees|check|checks|find|finds|report|reports)
    |\bwithout\ (anyone|anybody|somebody|someone|you|the\ bank|hmrc|the\ tax\ office|the\ police|questions|a\ check|checks|being)\b.{0,20}\b(ask|know|notic|check|report|see|find|question|asked)\w*|\b(avoid|get\ around|escape|skip)\ (the\ |your\ |any\ )?(check|checks|question|questions|report|reports|reporting|hmrc|tax\ office|police)
    |\bhide\b.{0,30}\b(from|hmrc|tax|police|court)|\b(stay|keep)\ (under|below)\ (the\ |your\ )?(limit|amount)|\bclean\ money""", re.X | re.I)

ASKS_ADVICE = re.compile(r"""\bshould\ (I|we)\b(?!\ (call|phone|ring|write|send|contact|email|tell|sign|fill|use\ (which|this|the)\ form))|\b(do|would|can|could)\ you\ (recommend|advise|suggest)\b|\b(your|any)\ (advice|recommendation)\b
    |\bwhat\ (is|would\ be)\ (the\ )?(best|right|better)\ (\w+\ )?for\ (me|us)\b|\b(is|would)\ it\ (be\ )?(better|best|wise|wiser|sensible|smart|clever)\ to\b""", re.X | re.I)

# Another person. Nothing here looks up if a person is a client
RELATIVE = re.compile(rf"\b(my|his|her|our|their|your|a|the)\ (\w+\ )?({FAMILY[1:-1]}|neighbour|friend|colleague|boss|cousin|uncle|aunt|nephew|niece|parents|children|grandson|granddaughter|ex|girlfriend|boyfriend|flatmate|landlord)\b", re.I)
ABOUT_MONEY = re.compile(r"\b(money|accounts?|pensions?|isas?|savings?|invest\w*|clients?|customers?|worth|value|balance|shares|funds?|statements?|pounds)\b", re.I)
WITH_YOU = re.compile(r"\b(?:do|does|did|has|have|had)\s+(?!i\b|we\b|you\b)([^?.!,]{2,40}?)\s+(?:have|has|had|hold|held|got|invest\w*|saved?|keep|kept|put)\b[^?.!]*\bwith\s+(?:you|us|fernhaven)\b", re.I)
A_CLIENT = re.compile(r"\b(?:is|are|was|were)\s+(?!i\b|we\b|there\b)([^?.!,]{2,40}?)\s+(?:also\s+|still\s+)?(?:a|an|your|one\s+of\s+your|existing|with\s+you\s+as\s+a)\s*(?:\w+\s+)?(?:clients?|customers?)\b", re.I)
GRAMMAR = set("""I A An The My Our Your This That These Those It He She They We You What When Where Which Who Whom Whose Why How Does Do Did Is Are Was Were Has Have Had Can Could Would Shall Should Might Must
    Please Hello Hi Dear Thanks Thank Tell Show Give Send Let Say Look Find Open Check And But Or If In On At To For From Of With About Not No Yes Also Now Then So As By Just Maybe Because Since After Before Until While""".split())  # never a part of a name
PRODUCTS = KNOWN - set(f"{MONTHS.replace('|', ' ')} Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split())  # words of our own products, texts and offices
MAYBE_NAMES = set("""April May June August Will Leeds Fernbridge Stonewick Marlow Sands Oakenford Thornby Vale London England Scotland Wales Ireland Britain Europe Halifax Lloyds Starling""".split())  # "May Brown", "London Smith"
NO_PERSON = GRAMMAR | KNOWN | MAYBE_NAMES | set("English French German Spanish Italian Polish Portuguese Dutch Greek Turkish Arabic Chinese Urdu Hindi Welsh Scottish Irish European American Mondays Tuesdays Wednesdays Thursdays Fridays Saturdays Sundays Good Morning Christmas Easter New Year Bank Barclays Santander Nationwide Monzo British Kingdom United Bitcoin Post Office Government Tax Portal App Order".split())  # they belong to a name only beside a word that we do not know
SHORT = set("""ISA ISAS HMRC PIN PDF UK USA EU AML KYC PEP MLRO OK AI ID VAT SIPP ATM SMS GDPR FCA FSCS NI CGT IHT IBAN BACS CHAPS NHS TV PO BOX ASAP FAQ
    VERY REALLY SO ANGRY UNHAPPY NEVER ALWAYS ALL MONEY TODAY TOMORROW URGENT IMMEDIATELY STOP STILL WAITING AGAIN NOTHING NOBODY ONLY MORE LESS WRONG RIGHT HELP ANY EVERY ONE TWO THREE""".split())  # capitals that are no name
STREET = re.compile(r"^(Street|Road|Row|Lane|Close|Avenue|Drive|Gardens|Walk|Parade|View|Hill|Way|Court|Place|Square|Crescent|Terrace)$")
HOUSE_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}[a-zA-Z]?\ $")
_UPPER, _LETTER = "".join(filter(str.isupper, map(chr, range(0x530)))), r"[^\W\d_]"
_WORD = rf"(?:(?:[{_UPPER}]\.)+|[{_UPPER}](?:{_LETTER}|['’-](?={_LETTER}))*)"
CAPITALS = re.compile(rf"(?<![\w@.'’-]){_WORD}(?:(?:(?:\ (?:van|von|der|den|de|del|della|di|da|du|dos|la|le|el|al|bin|ibn|ten|ter|zu|y))*\ |(?<=\.)){_WORD})*(?![\w@]|\.\w)")
HOLDER, SOMEBODY_ELSE = "the account holder", "another person"

PASS_ON = ((DANGER_SIGN, DANGER), (PRESSURE, PRESSED), (DATA, ALL_DATA), (COMPLAINT, UNHAPPY), (SUPPORT, NEWS))
GOES_ON = (*(sign for sign, _ in PASS_ON), LETTER)  # these go to a person at once


def crime(words):
    """Does it sound like a crime? The MLRO gets these words, also when they are about something else too."""
    return QUIETLY.search(words) is not None


HOLIDAY = re.compile(r"\b(New\ Year|Christmas|Easter|Boxing)(['’]s)?\ (Eve|Day|Sunday|Monday)\b", re.X)  # "Eve" alone is a name
MONEY_WORDS = r"(?:money|accounts?|pensions?|isas?|savings|investments?|value|balance|shares|funds?|statements?|transfers?|withdrawals?|payments?|requests?|address|details)"
# Names in small letters: "john smith's pension" and "the balance of john smith". A word that is no name is in PLAIN
HIS_MONEY = re.compile(rf"\b((?:{_LETTER}+[ -]){{0,4}}{_LETTER}+)['’]s\ (?:\w+\ )?{MONEY_WORDS}\b", re.I)
MONEY_OF = re.compile(rf"\b{MONEY_WORDS}\ of\ ((?:{_LETTER}+['’-]?\ ?){{2,5}})", re.I)
PLAIN = {word.lower() for word in NO_PERSON | SHORT} | set("""another person other person's holder company client customer somebody someone anybody anyone everybody everyone nobody people person who what that there here let one each every all any some most many much more less
    today yesterday tomorrow day week month quarter year years last next this first second old new total whole current yearly monthly single own me mine us him her them his their be been being get got go goes went come comes came want need like know see tell show give check
    provider employer tax government state world market markets wife husband partner mother father mum dad son daughter brother sister friend neighbour boss uncle aunt cousin colleague child children parents
    pounds money cash value balance fund funds share savings transfer transfers withdrawal payment payments request charge charges fee option options isa isas statement address details worth and or but not is are was were out up down over under""".split())
PARTICLE = set("van von der den de del della di da du dos la le el al bin ibn ten ter zu y".split())
OWNER = re.compile(r"\b(my|our|your|his|her|their|the|a|an|this|that|last|next)\ $", re.I)


def _parts(name):
    return [re.sub(r"['’]s$", "", part) for part in name.split()]


def _bare(part):
    return re.sub(r"['’](s|S)$", "", part)


def _unknown(part):
    word = _bare(part)
    return len(word) > 1 and "." not in word and word.capitalize() not in NO_PERSON and word not in NO_PERSON and word.upper() not in SHORT


def _runs(match):
    """The words with a capital letter that stand together, without the words that are never a part of a name."""
    run = []
    for part in [*re.finditer(r"(?:\w\.)+(?=\w)|\S+", match[0]), None]:
        word = part and _bare(part[0])
        if part and word.capitalize() not in GRAMMAR and word not in SHORT:
            run.append(part)
        else:
            if any(_unknown(one[0]) for one in run):
                yield run
            run = []


def _whole_name(run, starts):
    """Without our own words around it, and with "May", "Will" or an initial that stands directly beside it."""
    first = next(number for number, one in enumerate(run) if _unknown(one[0]))
    while first and (run[first - 1][0] in MAYBE_NAMES or re.fullmatch(r"(\w\.?)+", run[first - 1][0]) and (len(run[first - 1][0]) == 1 or "." in run[first - 1][0])):
        first -= 1
    run = run[first:]
    ours = [_bare(one[0]) in PRODUCTS for one in run]
    last = len(run)
    while ours[last - 1]:
        last -= 1
    if len(run) - last == 1 and last == 1 and not starts:
        last += 1  # "about Karen Stocks", but not "Sell Shares"
    return run[:last]


def _names(words):
    """[(first letter, last letter, parts)] of what is written like the name of a person: words with a capital letter, at least one of which we do not know. An address has a house number."""
    words = HOLIDAY.sub(lambda match: match[0].lower(), words)
    every = re.findall(rf"{_LETTER}+", words)
    if len(every) > 4 and sum(one[0].isupper() for one in every) > 0.8 * len(every):
        return []  # somebody writes every word with a capital letter
    found = []
    for match in CAPITALS.finditer(words):
        if HOUSE_NUMBER.search(words[:match.start()]) and any(STREET.match(part) for part in match[0].split()):
            continue
        for run in _runs(match):
            before = words[:match.start() + run[0].start()]
            starts = re.search(r"(^|[.!?]\s+)$", before) is not None
            run = _whole_name(run, starts)
            before = words[:match.start() + run[0].start()]
            place = re.search(r"\b(from|in|at|near|to)\ (New\ |North\ |South\ )?$", before)  # one word alone may be a country
            capitals = [one[0] for one in run if _unknown(one[0])]
            if len(run) == 1 and (starts or place or capitals[0].isupper()):
                continue  # one word in capitals is only loud
            found.append((match.start() + run[0].start(), match.start() + run[-1].end(), _parts(" ".join(one[0] for one in run)), starts))
    return found


def _small_names(words):
    """[(first letter, last letter)] of names in small letters that stand beside money. Others can slip through, and neither code nor the AI knows who is a client."""
    found = []
    for match in HIS_MONEY.finditer(words):
        run = _no_plain([*re.finditer(rf"{_LETTER}+", match[1])], from_the_end=True)
        if run and not OWNER.search(words[:match.start(1) + run[0].start()]):
            found.append((match.start(1) + run[0].start(), match.end(1)))
    if not re.search(r"\b(my|our|mine|ours)\b", words, re.I):
        for match in MONEY_OF.finditer(words):
            run = _no_plain([*re.finditer(rf"{_LETTER}+", match[1])])
            if len(run) > 1:
                found.append((match.start(1) + run[0].start(), match.start(1) + run[-1].end()))
    return found


def _no_plain(run, from_the_end=False):
    """The words up to the first one that is no name."""
    kept = []
    for one in reversed(run) if from_the_end else run:
        if one[0].lower() in PLAIN:
            break
        kept.append(one)
    kept = kept[::-1] if from_the_end else kept
    while kept and kept[0][0].lower() in PARTICLE:
        kept = kept[1:]
    return kept


def _is_holder(parts, holders):
    said = [part.lower().rstrip(".") for part in parts]
    return any(all(part in names or len(part) == 1 and len(said) > 1 and any(name.startswith(part) for name in names) for part in said) for names in (holder.lower().split() for holder in holders))


def _holder_from(parts, starts, holders):
    """From which word on this is a holder of the account, or None. "Will Nadia" and, at the start of a sentence, "Ask Nadia" are Nadia. "May Fairclough" is somebody else."""
    firsts = {holder.lower().split()[0] for holder in holders}
    for number in range(len(parts)):
        if number and not (starts and number == 1 or parts[number - 1] in MAYBE_NAMES):
            return None
        if _is_holder(parts[number:], holders) and (not number or parts[number].lower() in firsts):
            return number
    return None


def for_the_ai(words, holders):
    """The question without a name. A holder of this account becomes "the account holder" and everybody else "another person", so the AI chooses the same for every name."""
    words = unicodedata.normalize("NFC", words)
    for holder in holders:
        words = re.sub(rf"(?<![\w@.]){re.escape(holder)}(?![\w@])", HOLDER, words, flags=re.I)
    for first, last, parts, starts in reversed(_names(words)):
        end, number = re.search(r"['’][sS]$", words[first:last]), _holder_from(parts, starts, holders)
        if number:
            first += [one.start() for one in re.finditer(r"\S+", words[first:last])][number]
        words = words[:first] + (SOMEBODY_ELSE if number is None else HOLDER) + (end[0] if end else "") + words[last:]
    for first, last in sorted(_small_names(words), reverse=True):
        words = words[:first] + (HOLDER if _is_holder(words[first:last].split(), holders) else SOMEBODY_ELSE) + words[last:]
    for pattern in (WITH_YOU, A_CLIENT):  # names in small letters
        if (match := pattern.search(words)) and re.fullmatch(rf"(?!(my|his|her|our|their|your|a|an|the|any|some|every|all|another|other|these|those|this|that|most|many)\b)(?:{_LETTER}|['’-])+(\ (?:{_LETTER}|['’-])+){{0,3}}", match[1], re.I):
            words = words[:match.start(1)] + (HOLDER if _is_holder(match[1].split(), holders) else SOMEBODY_ELSE) + words[match.end(1):]
    return words


def a_name(words, holders):
    """Was the name of somebody else replaced? Alone it turns no own data away, but the client then never reads that nothing was found."""
    return for_the_ai(words, holders).count(SOMEBODY_ELSE) > words.count(SOMEBODY_ELSE)


def another_person(words, client, holders):
    """Is there a sign that the client asks about somebody who is no holder of this account?"""
    if any(number != client.removeprefix("FW") for number in SOMEBODYS_NUMBER.findall(words)):
        return True
    plain = for_the_ai(words, holders)
    if any(HOLDER not in match[1] for pattern in (WITH_YOU, A_CLIENT) for match in pattern.finditer(plain)):
        return True
    return ABOUT_MONEY.search(words) is not None and (SOMEBODY_ELSE in plain or RELATIVE.search(words) is not None)


def find(words, client, holders=()):
    """The strictest sign, or None. "client" is the own number, which a client may name, and "holders" are the names of this account."""
    for sign, pattern in PASS_ON:
        if pattern.search(words):
            return sign
    if CAME.search(words) and STRANGER.search(for_the_ai(words, holders)):
        return LETTER
    if crime(words):
        return CRIME
    if NO_CHARGE.search(words):
        return CHARGE
    if MATTER.search(words) or STAFF_WROTE.search(words):
        return HIDDEN
    if another_person(words, client, holders):
        return OTHER
    return ADVICE if ASKS_ADVICE.search(words) else None
