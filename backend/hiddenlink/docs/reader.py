"""PDF reading and page finding. Text in a PDF is data and is never treated as an instruction."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .evidence import fix_glyphs, normalise

# (pattern, points). A page must reach MIN_SCORE, and headings matter more than passing mentions.
SIGNALS: dict[str, list[tuple[str, float]]] = {
    "commodity": [(r"commodity price risks?", 3), (r"commodity risks?", 2), (r"exposure in inr", 4),
                  (r"exposure in quantity", 4), (r"hedged through commodity derivatives", 5),
                  (r"hedging activities", 1), (r"raw material (?:price|cost)", 1.5), (r"commodity hedg", 2)],
    # Prose about input costs, usually in the MD&A and far from any table.
    "commodity_text": [(r"raw materials? (?:price|cost)|(?:price|cost)s? of (?:key |major |our )?raw materials?", 2),
                       (r"(?:crude|rubber|palm oil|steel|aluminium|copper|coal|coke|fuel|wheat|sugar|milk|polymer|carbon black|"
                        r"monomer|gas|zinc|alumina|lead|platinum)[^.]{0,50}\bprices?\b", 1.5),
                       (r"\bprices? of (?:crude|rubber|palm|steel|aluminium|copper|coal|fuel|wheat|sugar|milk|gas)", 1.5),
                       (r"(?:input|commodity) (?:cost|price)s?", 1.5), (r"volatil|inflation", 0.5)],
    "currency": [(r"foreign (?:currency|exchange) risks?", 3), (r"currency risks?", 2),
                 (r"unhedged foreign currency", 4), (r"forward (?:exchange )?contracts?", 1),
                 (r"\busd\b|us dollars?", 1), (r"sensitivity", 1.5), (r"strengthen|weaken|appreciat|depreciat", 1)],
    "interest_rate": [(r"interest rate risks?", 3), (r"(?:floating|variable) (?:interest )?rate", 2),
                      (r"basis points?|\bbps\b", 1.5), (r"sensitivity", 1), (r"borrowings", 0.5)],
    "customer": [(r"information about major customers?", 5), (r"major customers?", 2),
                 (r"10 ?% (?:or more )?of (?:the )?(?:company|group|total)", 3),
                 (r"(?:single|one|no) (?:external )?customer", 2), (r"segment", 0.5)],
    "group": [(r"related part(?:y|ies) disclosures?", 3), (r"related part(?:y|ies)", 1), (r"holding company", 1),
              (r"promoters?", 0.5), (r"fellow subsidiar", 1.5)],
}
MIN_SCORE = 3.0
MAX_REPEATS = 3


@dataclass(frozen=True)
class Page:
    number: int      # 1-based position in the PDF file (what a viewer shows), not the printed page number
    text: str        # reading order: correct for prose, including two-column pages
    layout: str = "" # row order: correct for tables

    @property
    def readings(self) -> tuple[str, ...]:
        return (self.text, self.layout)


@dataclass(frozen=True)
class Document:
    symbol: str
    sha256: str
    pages: tuple[Page, ...]

    def page(self, number: int) -> Page:
        return self.pages[number - 1]


def read_pdf(path: Path, symbol: str) -> Document:
    with pymupdf.open(path) as pdf:
        if pdf.needs_pass:
            raise ValueError(f"{path.name}: password protected")
        pages = tuple(Page(i, fix_glyphs(p.get_text("text")), fix_glyphs(p.get_text("text", sort=True)))
                      for i, p in enumerate(pdf, start=1))
    return Document(symbol, hashlib.sha256(path.read_bytes()).hexdigest(), pages)


def score_page(text: str, kind: str) -> float:
    low = normalise(text).lower()
    return sum(pts * min(len(re.findall(pat, low)), MAX_REPEATS) for pat, pts in SIGNALS[kind])


def find_pages(doc: Document, kind: str, limit: int = 8) -> list[tuple[int, float]]:
    """Best pages for one exposure type, highest score first (earlier page wins a tie)."""
    scored = [(p.number, score_page(p.text, kind)) for p in doc.pages]
    return sorted((x for x in scored if x[1] >= MIN_SCORE), key=lambda x: (-x[1], x[0]))[:limit]


def routed_pages(doc: Document, per_kind: int = 8) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for kind in SIGNALS:
        for n, _ in find_pages(doc, kind, per_kind):
            out.setdefault(n, []).append(kind)
    return dict(sorted(out.items()))
