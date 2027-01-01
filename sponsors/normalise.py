import re

LEGAL_SUFFIXES = {"LIMITED", "LTD", "PLC", "LLP", "LLC", "CIC", "CYFYNGEDIG", "CYF"}
_TRADING_AS = re.compile(r"[\s(]+(?:T/A|T/AS|TRADING AS)\b.*$")
_DROP = re.compile(r"[.']")  # "J.SMITH" and "MCDONALD'S" read the same with or without them
_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


def normalise_name(name):
    """Comparable form of an organisation name. The register and Companies House use the same rules."""
    text = _TRADING_AS.sub("", name.upper())  # keep the legal name, drop the trading name
    text = text.replace("&", " AND ").replace("+", " AND ")
    words = _NON_ALNUM.sub(" ", _DROP.sub("", text)).split()
    if words[:1] == ["THE"]:
        words = words[1:]
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


_STREET = re.compile(r"(?<![\w-])(road|street|lane|way|avenue|house)(?![\w-])", re.IGNORECASE)
_STREET_TOWNS = {"street", "chester-le-street"}  # real towns the street check would drop
_SMALL_WORDS = {"on", "upon", "under", "le", "in", "de", "and", "of", "the"}


def clean_city(raw):
    """A city name from the register's free-text town column, or "" when it is not one (a street address)."""
    parts = (part.strip(" .,;:'\"-()") for part in " ".join(raw.split()).split(","))
    text = next((part for part in parts if part), "")  # ",London" and "London, UK" both read London
    if text.lower() == "chester le street":
        text = "chester-le-street"
    if not text or re.search(r"\d", text) or (_STREET.search(text) and text.lower() not in _STREET_TOWNS):
        return ""

    def case(match):
        word = match.group().lower()
        return word if word in _SMALL_WORDS and match.start() else word.capitalize()

    return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)*", case, text)
