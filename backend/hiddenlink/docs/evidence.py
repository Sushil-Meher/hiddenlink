"""Evidence rules: no supporting quote, no link.

Learned from the local-model probe (docs/decisions/001): a quote can be genuine and still not support the claim, and an
entry without an amount can slip past an amount check. So a quote must be on the page AND name the factor AND contain the
amount; a claim without an amount always needs a person.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from ..config import REFERENCE

# A digit may follow a stray rupee glyph (H3,963) but not other letters (FY2025).
NUMBER = re.compile(r"(?:(?<![\w.,])|(?<=\bH)|(?<=\bJ))\(?-?\d[\d,]*(?:\.\d+)?\)?(?![\w])")
UNIT_TO_CRORE = {"crore": 1.0, "million": 0.1, "lakh": 0.01, "billion": 100.0, "thousand": 1e-4, "rupee": 1e-7}
_UNIT_WORDS = [("crore", r"crores?|cr\.?"), ("million", r"millions?|mn\.?"), ("lakh", r"lakhs?|lacs?"),
               ("billion", r"billions?|bn\.?"), ("thousand", r"thousands?")]
# Many PDFs map the rupee glyph to a stray letter or symbol (H, J, `), so "H Million" means rupees in million.
_CURRENCY = r"(?:₹|rs\.?|inr|rupees|`|(?<![a-z])[hj](?![a-z]))"


@lru_cache
def factors() -> dict[str, dict]:
    raw = json.loads((REFERENCE / "factors.json").read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if not k.startswith("_")}


# Some PDFs (TCS's 2024-25 report) map digits and symbols to rare Greek, Coptic and Tibetan code points through a broken
# font table. Decoded against figures we could verify: revenue 2ϱϱ,32ϰ = 255,324 crore; EPS 13ϰ͘1ϵ = 134.19. Only code points
# that do not occur in ordinary Indian annual reports are mapped, and this runs before NFKC (which would turn U+037E into ';').
GLYPHS = str.maketrans({"Ϭ": "0", "ϯ": "3", "ϰ": "4", "ϱ": "5", "ϲ": "6", "ϳ": "7", "ϴ": "8",
                        "ϵ": "9", "й": "%", "͘": ".", "ͬ": "/", "༤": "₹", "ͻ": "•",
                        "Ͳ": "-", ";": "(", "Ϳ": ")", "ʹ": "–", "͞": "“", "͟": "”",
                        "͗": ":"})


def fix_glyphs(text: str) -> str:
    return text.translate(GLYPHS)


def normalise(text: str) -> str:
    """Make PDF text comparable: broken digit glyphs, ligatures, dashes, quotes, soft hyphens and whitespace."""
    t = unicodedata.normalize("NFKC", fix_glyphs(text)).replace("­", "")
    t = re.sub(r"[‐-―−]", "-", t)
    t = re.sub(r"[‘’‛]", "'", t)
    t = re.sub(r"[“”]", '"', t)
    return re.sub(r"\s+", " ", t).strip()


def parse_number(token: str) -> float | None:
    t = token.strip()
    neg = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    body = t.strip("()-").replace(",", "")
    try:
        x = float(body)
    except ValueError:
        return None
    return -x if neg else x


def numbers_in(text: str) -> list[float]:
    return [v for m in NUMBER.finditer(text) if (v := parse_number(m.group())) is not None]


def mentions(factor: str, text: str) -> bool:
    low = normalise(text).lower()
    return any(re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", low) for a in factors()[factor]["aliases"])


def match_factor(name: str, type_: str | None = None) -> str | None:
    """Canonical factor for a free-text name. The longest matching alias wins, so 'palm oil' is not 'crude oil'."""
    low = normalise(name).lower()
    best, length = None, 0
    for key, f in factors().items():
        if type_ and f["type"] != type_:
            continue
        for a in f["aliases"]:
            if len(a) > length and re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", low):
                best, length = key, len(a)
    return best


def detect_unit(text: str) -> str | None:
    """Reporting unit from an explicit statement such as '(₹ in crore)'. None when absent or contradictory."""
    low = normalise(text).lower()
    found = set()
    for unit, words in _UNIT_WORDS:
        # "(K crore)", "(C in crore)", "I in crore": the rupee sign printed as a stray single letter; "(crore)" alone
        if re.search(rf"\((?:{words})\)|\(\s*[a-z`₹]\s+(?:in\s+)?(?:{words})\s*\)|(?:^|\s)[a-z`₹]\s+in\s+(?:{words})(?![a-z])", low) or \
           re.search(rf"{_CURRENCY}\s*(?:in\s+|\()?\s*(?:[\d,.]+\s*)?(?:{words})(?![a-z])", low) or \
           re.search(rf"(?:amounts?|figures|exposure)\s+(?:are\s+)?in\s+(?:{_CURRENCY}\s*)?(?:{words})(?![a-z])", low):
            found.add(unit)
    return found.pop() if len(found) == 1 else None


def to_crore(amount: float, unit: str) -> float:
    return amount * UNIT_TO_CRORE[unit]


@dataclass(frozen=True)
class Verdict:
    status: str                # accept | review | reject
    reasons: tuple[str, ...]


def on_page(quote: str, texts) -> bool:
    """True if the quote is verbatim in any reading of the page. PDFs have more than one valid reading order."""
    q = normalise(quote)
    return bool(q) and any(q in normalise(t) for t in ([texts] if isinstance(texts, str) else texts))


_SECTION = re.compile(r"((?<!fixed )interest rate|variable rate|floating rate)|(?:currency|exchange|commodity|credit|liquidity|price|equity) risk")


def in_interest_section(quote: str, page_text, factor: str) -> bool:
    """Rows in an interest-rate table rarely repeat the words. Accept such a row only when the nearest risk heading above
    it, on the same page, is about interest rates. No other factor gets this allowance."""
    if factor != "interest_rate":
        return False
    for t in [page_text] if isinstance(page_text, str) else page_text:
        page = normalise(t).lower()
        at = page.find(normalise(quote).lower())
        last = None
        for m in _SECTION.finditer(page, 0, max(at, 0)):
            last = m
        if last is not None and last.group(1):
            return True
    return False


def in_currency_columns(quote: str, page_text, factor: str, reach: int = 600) -> bool:
    """A row of a table whose columns are currencies ('USD EUR GBP Others'). Accepted only for a currency factor, and only
    when a heading naming that currency and at least one other currency sits shortly above the row on the same page."""
    if factors().get(factor, {}).get("type") != "currency":
        return False
    others = [k for k, v in factors().items() if v["type"] == "currency" and k != factor]
    for t in [page_text] if isinstance(page_text, str) else page_text:
        page = normalise(t)
        at = page.find(normalise(quote))
        if at <= 0:
            continue
        above = page[max(0, at - reach):at]
        if mentions(factor, above) and any(mentions(o, above) for o in others):
            return True
    return False


def check(quote: str, page_text, factor: str, amount: float | None) -> Verdict:
    """`page_text` is one text or several readings of the same page. `amount` is exactly as printed."""
    q = normalise(quote)
    if len(q) < 8:
        return Verdict("reject", ("quote is missing or too short",))
    if not on_page(q, page_text):
        return Verdict("reject", ("quote is not on the page",))
    if factor not in factors():
        return Verdict("reject", ("unknown factor",))
    if not mentions(factor, q) and not in_interest_section(q, page_text, factor) \
            and not in_currency_columns(q, page_text, factor):
        return Verdict("reject", ("quote does not mention the factor",))
    if amount is None:
        return Verdict("review", ("no amount to check",))
    if not any(abs(abs(n) - abs(amount)) < 1e-9 * max(1, abs(amount)) for n in numbers_in(q)):
        return Verdict("reject", ("quote does not contain the amount",))
    return Verdict("accept", ())
