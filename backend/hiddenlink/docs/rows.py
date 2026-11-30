"""Rule-based reader for market-risk table rows (currency and interest rate). No language model.

Only rows whose first value column holds a number are used: a leading dash means nothing this year, and the next number
would be last year's. The latest matching page wins, because consolidated notes follow standalone ones.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .evidence import check, detect_unit, factors, fix_glyphs, in_interest_section, mentions, normalise, numbers_in
from .reader import Document, find_pages

_VALUE = re.compile(r"\(?-?\d[\d,]*(?:\.\d+)?\)?|(?<!\S)[-–—](?!\S)")
_DEBT = re.compile(r"borrowing|variable|floating|lease liabilit|term loan|financial liabilit|rupee loan|debt", re.I)
_SKIP = re.compile(r"fixed|investment|deposit|asset|receivable|non-interest|equity|maturit", re.I)


@dataclass(frozen=True)
class Row:
    factor: str
    amount: float
    quote: str
    page: int


def split_row(line: str) -> tuple[str, list[str]] | None:
    """('USD*', ['6,847', '(6,847)']) or None when the line is not a label followed by values."""
    flat = normalise(line)
    m = re.match(r"^(?P<label>[A-Za-z][^\d]*?)\s+(?=\(?-?\d|[-–—](?:\s|$))(?P<rest>.+)$", flat)
    if not m:
        return None
    vals = _VALUE.findall(m["rest"])
    left = _VALUE.sub("", m["rest"])
    if not vals or len(re.sub(r"[^A-Za-z]", "", left)) > 3:        # prose, not a table row
        return None
    return m["label"].strip(), vals


def _side_by_side(vals: list[str]) -> float | None:
    """A row printing the foreign amount and the rupee amount for two years: FC now, FC before, rupees now, rupees before.
    The foreign figure (in units) is then thousands of times the rupee figure (in crore or lakh); take the rupee one."""
    nums = [numbers_in(v)[0] if numbers_in(v) else None for v in vals]
    if len(nums) == 4 and None not in nums and nums[2] and abs(nums[0]) > 1000 * abs(nums[2]):
        return nums[2]
    return None


def _first_number(vals: list[str]) -> float | None:
    n = numbers_in(vals[0])
    return n[0] if n else None


_FOREIGN_UNITS = re.compile(r"\bFC\b|in foreign currency|foreign currency in|in millions? fc", re.I)


def currency_rows(doc: Document) -> list[Row]:
    out = []
    codes = {k: v for k, v in factors().items() if v["type"] == "currency"}
    for n, _ in find_pages(doc, "currency", 12):
        page = doc.page(n)
        foreign = False                  # inside a block stated in foreign-currency units, not rupees
        for line in page.layout.splitlines():
            if _FOREIGN_UNITS.search(line) and not detect_unit(line):
                foreign = True
            elif detect_unit(line):
                foreign = False
            r = split_row(line)
            if foreign or not r or len(r[1]) < 2 or len(r[0]) > 32:
                continue
            hits = [f for f in codes if mentions(f, r[0])]
            amount = _side_by_side(r[1]) or _first_number(r[1])
            if len(hits) != 1 or not amount:
                continue
            q = normalise(line)
            if check(q, page.readings, hits[0], amount).status == "accept":
                out.append(Row(hits[0], amount, q, n))
    return _latest(out, doc)


def interest_rows(doc: Document) -> list[Row]:
    out = []
    for n, _ in find_pages(doc, "interest_rate", 12):
        page = doc.page(n)
        for line in page.layout.splitlines():
            r = split_row(line)
            if not r or not _DEBT.search(r[0]) or _SKIP.search(r[0]) or len(r[0]) > 80:
                continue
            amount, q = _first_number(r[1]), normalise(line)     # balances are positive; a bracket here is a cash flow or a sensitivity
            if not amount or amount < 0 or not in_interest_section(q, page.readings, "interest_rate"):
                continue
            if check(q, page.readings, "interest_rate", amount).status == "accept":
                out.append(Row("interest_rate", amount, q, n))
    return _latest(out, doc)


_ROW = re.compile(r"net|total|exposure|receivable|assets|liabilit", re.I)
_NUM = re.compile(r"^\(?-?\d[\d,]*(?:\.\d+)?\)?$")


def _lines(page) -> list[list[tuple[float, float, str]]]:
    """Words grouped into visual lines: [(x0, x1, word)], top to bottom."""
    rows: dict[int, list] = {}
    for x0, y0, x1, y1, w, *_ in page.get_text("words"):
        rows.setdefault(round((y0 + y1) / 2 / 3), []).append((x0, x1, fix_glyphs(w)))
    return [sorted(v) for _, v in sorted(rows.items())]


def _header_columns(words) -> dict[str, float]:
    """Currency factor -> x centre of its name, when a line names two or more currencies."""
    text = " ".join(w for *_, w in words)
    found = {}
    for key, f in factors().items():
        if f["type"] != "currency":
            continue
        for alias in sorted(f["aliases"], key=len, reverse=True):
            parts = alias.split()
            for i in range(len(words) - len(parts) + 1):
                if [w.lower().strip(",.()*") for *_, w in words[i:i + len(parts)]] == parts:
                    found[key] = (words[i][0] + words[i + len(parts) - 1][1]) / 2
                    break
            if key in found:
                break
    return found if len(found) >= 2 and len(text) < 160 else {}


def currency_column_rows(doc: Document, path: Path) -> list[Row]:
    """Tables with currencies as column headings. Each number goes to the heading closest to it horizontally, and only the
    first labelled row under a heading is used (the current year comes first in these reports)."""
    out = []
    with pymupdf.open(path) as pdf:
        for n, _ in find_pages(doc, "currency", 12):
            lines = _lines(pdf[n - 1])
            for i, words in enumerate(lines):
                cols = _header_columns(words)
                if not cols:
                    continue
                for row in lines[i + 1:i + 7]:
                    label = " ".join(w for *_, w in row if not _NUM.match(w))
                    nums = [((a + b) / 2, w) for a, b, w in row if _NUM.match(w)]
                    if not _ROW.search(label) or len(nums) < 2:
                        continue
                    gap = min((abs(p - q) for p in cols.values() for q in cols.values() if p != q), default=60)
                    for factor, x in cols.items():
                        near = min(nums, key=lambda t: abs(t[0] - x))
                        amount = numbers_in(near[1])
                        if abs(near[0] - x) > gap / 2 or not amount or not amount[0]:
                            continue
                        line_text = normalise(" ".join(w for *_, w in row))
                        if check(line_text, doc.page(n).readings, factor, amount[0]).status == "accept":
                            out.append(Row(factor, amount[0], line_text, n))
                    break
    return _latest(out, doc)


def basis(doc: Document, page: int) -> int:
    """2 for a page headed consolidated, 0 for standalone, 1 when the running header does not say."""
    t = doc.page(page).text
    head = (t[:300] + " " + t[-300:]).lower()
    return 2 if "consolidated" in head else 0 if "standalone" in head else 1


def _latest(rows: list[Row], doc: Document | None = None) -> list[Row]:
    """For each factor: consolidated pages first, then the later page, then the largest figure on it. Most reports put the
    consolidated notes last, but not all (TCS puts them first), so a page header saying which one wins over position."""
    def rank(r: Row):
        return (basis(doc, r.page) if doc else 1, r.page, abs(r.amount))
    best: dict[str, Row] = {}
    for r in rows:
        if r.factor not in best or rank(r) > rank(best[r.factor]):
            best[r.factor] = r
    return list(best.values())
