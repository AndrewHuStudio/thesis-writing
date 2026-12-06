"""Chinese bigrams and normalized identifiers for SQLite FTS5."""

import re
import unicodedata

CJK = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
WORDS = re.compile(rf"[{CJK}]+|[a-z0-9]+(?:[./-][a-z0-9]+)*")
STANDARDS = re.compile(r"(?<![a-z0-9])((?:gb|ws|jgj|db\d+)(?: */ *t)?) *(\d{2,6})(?: *- *(\d{4}))?")
ROOMS = re.compile(r"(?<![a-z0-9])r\d{7}(?![a-z0-9])")
NUMBERS = re.compile(r"(?<![a-z0-9.])\d{1,3}(?:\.\d{1,3})+[a-z]?(?![a-z0-9.])")
TABLE_NUMBERS = re.compile(r"(?:续表|表)\s*(\d{1,3}(?:\.\d{1,3})*[a-z]?)(?![a-z0-9.])")
JOIN_DOTS = re.compile(r"(?<=\d)\s*[.·]\s*(?=\d)")


def normalize(text):
    return JOIN_DOTS.sub(".", unicodedata.normalize("NFKC", text).lower()
                         .translate(str.maketrans("–—−", "---")))


def _token(word):
    if word.isalnum():
        return word
    return "x" + word.encode().hex()


def terms(text, *, query=False):
    for match in WORDS.finditer(normalize(text)):
        word = match[0]
        if word.isascii():
            yield _token(word)
        else:
            if not query or len(word) == 1:
                yield from word
            yield from (word[i:i + 2] for i in range(len(word) - 1))


def named_standards(text):
    matches = STANDARDS.finditer(normalize(text))
    return ["s" + _token(re.sub(r"\s", "", m[1]) + m[2] + ("-" + m[3] if m[3] else ""))
            for m in matches]


def identifiers(text):
    normalized = normalize(text)
    ids = set(named_standards(text))
    ids.update(named_standards(re.sub(r"-\s*\d{4}(?!\d)", "", normalized)))
    ids.update("r" + m[0] for m in ROOMS.finditer(normalized))
    ids.update("n" + _token(m[0]) for m in NUMBERS.finditer(normalized))
    ids.update("t" + _token(m[1]) for m in TABLE_NUMBERS.finditer(normalized))
    return ids


def match_expression(query):
    words = list(dict.fromkeys(terms(query, query=True)))
    lexical = " OR ".join(f'"{word}"' for word in words[:180])
    exact = " OR ".join(f'exact:"{word}"' for word in sorted(identifiers(query)))
    return " OR ".join(filter(None, (exact, lexical)))
