"""The last gate for what people write. A reply that holds a word from hidden-words.json, a phrase from reply-phrases.json that hints at a hidden matter, or the number of another client does not go out.

It knows only the words and the number of the client, and never if there is a hidden matter. So a reply that comes back tells its writer nothing about the client."""
import json
import re

from app.rules import DATA, HIDDEN_WORDS, TEXTS, looks_hidden

PHRASES = [re.compile(one["pattern"], re.I) for one in json.loads((DATA / "reply-phrases.json").read_text(encoding="utf-8"))["phrases"]]
INSTEAD = "Say only how far the request is, in the words that the client sees on the page."


def _prepared(words):
    """As reply-phrases.json says: all white space and every hyphen become one space, and every curly apostrophe a straight one."""
    return re.sub(r"[\s\u00ad\u200b\u2060\u2010-\u2015\u2212-]+", " ", re.sub("[\u2018\u2019\u02bc]", "'", words)).strip()


def _phrases(words):
    return [found[0].strip() for phrase in PHRASES if (found := phrase.search(words))]


def _without_our_texts(words):
    """A text of ours that stands word for word in the reply is no hint, because every client may read it."""
    ours = {_prepared(version["text"]) for entry in TEXTS.values() for version in entry["words"]}
    for one in sorted(filter(_phrases, ours), key=len, reverse=True):
        words = re.sub(re.escape(one), " . ", words, flags=re.I)
    return words


def hints(words):
    """The phrases about a hidden matter in these words, apart from our own texts."""
    return _phrases(_without_our_texts(_prepared(words)))


def reason(words, client):
    """Why this reply goes back to its writer, or None when it can go out."""
    words = _prepared(words)
    if any(number.upper().replace(" ", "") != client for number in re.findall(r"\bFW ?\d{4}\b", words, re.I)):
        return "It holds the number of another client."
    found = [word for word in HIDDEN_WORDS if looks_hidden(words, [word])] or _phrases(_without_our_texts(words))
    return f"A client must not read these words: {', '.join(found)}. {INSTEAD}" if found else None
