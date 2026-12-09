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
