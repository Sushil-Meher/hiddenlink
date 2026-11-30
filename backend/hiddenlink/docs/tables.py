"""Rule-based reader for the SEBI commodity-risk table. No language model is involved.

Anything it is not sure about (unit missing, header not recognised, hedge out of range) is left as None, never guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .evidence import detect_unit, fix_glyphs, match_factor, normalise, parse_number, to_crore

NIL = {"-", "--", "nil", "n.a.", "na", "not applicable", "n/a", "none", ""}


@dataclass(frozen=True)
class CommodityRow:
    name: str
    factor: str | None
    amount: float | None         # as printed
    unit: str | None
    amount_crore: float | None
    quantity: str | None
    hedged: float | None         # 0..1, None if not stated
    row_text: str                # cells joined, for the reviewer


def _cell(x) -> str:
    return normalise(x or "")


def _number(cell: str) -> float | None:
    m = re.search(r"\(?-?\d[\d,]*(?:\.\d+)?\)?", cell)
    return parse_number(m.group()) if m else None


def _header(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    """Header text is often split over several rows, so columns are read cumulatively from the top."""
    width = max(len(r) for r in rows)
    acc = [""] * width
    for i, r in enumerate(rows[:5]):
        for j, c in enumerate(r):
            acc[j] = f"{acc[j]} {c}".strip().lower()
        cols = {}
        for j, h in enumerate(acc):
            if "inr" in h or ("exposure" in h and re.search(r"crore|lakh|million|₹|rs\b", h)):
                cols.setdefault("amount", j)
            elif "quantity" in h:
                cols.setdefault("quantity", j)
            elif re.search(r"commodity name|name of (?:the )?commodity|^commodity\b|particulars", h):
                cols.setdefault("name", j)
            if re.search(r"\btotal\b", h) and "exposure" not in h:
                cols["total"] = j
        if {"amount", "name"} <= cols.keys() and "quantity" in cols:
            first = i + 1
            while first < len(rows) and _number(rows[first][cols["amount"]] if cols["amount"] < len(rows[first]) else "") is None \
                    and _is_header_row(rows[first]):
                for j, c in enumerate(rows[first]):
                    acc[j] = f"{acc[j]} {c}".strip().lower()
                    if re.search(r"\btotal\b", c.lower()):
                        cols["total"] = j
                first += 1
            return first, cols
    return None


def _is_header_row(row: list[str]) -> bool:
    return bool(re.search(r"domestic|international|otc|exchange|total|hedged", " ".join(row).lower()))


_CONTINUES = re.compile(r"[/,&-]$|\band$", re.I)


def _explode(raw: list[str | None], cols: dict[str, int]) -> list[list[str]]:
    """One table row whose cells each hold several lines becomes several rows. A name that wraps ('Furnace Oil/' then
    'LSHS/LDO') is joined first. If the line counts still disagree, the row is dropped rather than guessed."""
    lines = [[x.strip() for x in (c or "").splitlines() if x.strip()] for c in raw]
    k = len(lines[cols["amount"]]) if cols["amount"] < len(lines) else 0
    if k <= 1:
        return [[_cell(c) for c in raw]]
    name = lines[cols["name"]] if cols["name"] < len(lines) else []
    joined: list[str] = []
    for part in name:
        if joined and _CONTINUES.search(joined[-1]):
            joined[-1] = f"{joined[-1]} {part}"
        else:
            joined.append(part)
    if len(joined) != k:
        return []
    out = []
    for i in range(k):
        row = []
        for j, cell in enumerate(lines):
            col = joined if j == cols["name"] else cell
            row.append(_cell(col[i]) if len(col) == k else (_cell(col[0]) if len(col) == 1 else ""))
        out.append(row)
    return out


def _share_names(rows: list[list[str]], raw_rows, cols: dict[str, int]) -> list[list[str]]:
    """Some detectors put every commodity name in the first row's name cell and leave the rows below it empty (Hindalco).
    Hand the names out in order, joining a name that wraps after a slash. Unchanged if the counts do not match."""
    if not rows or cols["name"] >= len(raw_rows[0]):
        return rows
    lines = [x.strip() for x in (raw_rows[0][cols["name"]] or "").splitlines() if x.strip()]
    empty = 1
    while empty < len(rows) and not rows[empty][cols["name"]] and _number(rows[empty][cols["amount"]]) is not None:
        empty += 1
    if len(lines) <= 1 or empty == 1:
        return rows
    names: list[str] = []
    wraps = False                       # only the line just read decides, so a joined name cannot swallow the next one
    for part in lines:
        if names and wraps:
            names[-1] = f"{names[-1]} {part}"
            wraps = False
        else:
            names.append(part)
            wraps = bool(re.search(r"\S/(?:\s|$)", part))
    if len(names) != empty:
        return rows
    out = [list(r) for r in rows]
    for i in range(empty):
        out[i][cols["name"]] = _cell(names[i])
    return out


def parse_rows(raw_rows: list[list[str | None]], page_text: str = "") -> list[CommodityRow]:
    rows = [[_cell(c) for c in r] for r in raw_rows]
    if not rows or (head := _header(rows)) is None:
        return []
    start, cols = head
    rows = rows[:start] + [x for raw in raw_rows[start:] for x in _explode(list(raw), cols)]
    rows = rows[:start] + _share_names(rows[start:], raw_rows[start:], cols)
    unit = detect_unit(" ".join(" ".join(r) for r in rows[:start])) or detect_unit(page_text)
    out = []
    for r in rows[start:]:
        get = lambda k, r=r: r[cols[k]] if k in cols and cols[k] < len(r) else ""  # noqa: E731
        name = get("name")
        if name.lower() in NIL or re.match(r"(?:grand )?total\b", name.lower()):
            continue
        amount = _number(get("amount"))
        if amount is None and not get("quantity"):
            continue
        row_unit = detect_unit(get("amount")) or unit       # "₹ 3,963 crore" inside the cell beats the page heading
        hedged = None
        if "total" in cols:
            cell = get("total")
            if cell.lower() in NIL - {""}:
                hedged = 0.0 if cell.lower() in {"-", "--", "nil"} else None
            elif (h := _number(cell)) is not None and 0 <= h <= 100:
                hedged = h / 100
        out.append(CommodityRow(
            name, match_factor(name, "commodity"), amount, row_unit,
            to_crore(amount, row_unit) if amount is not None and row_unit else None,
            get("quantity") or None, hedged, " | ".join(c for c in r if c)))
    return out


def _cells(page, table) -> list[list[str | None]]:
    """Cell text taken by position. Table.extract() drops spaces and moves commas and decimal points."""
    return [[None if box is None else page.get_text("text", clip=pymupdf.Rect(box), sort=True) for box in row.cells]
            for row in table.rows]


def commodity_table(path: Path, page_number: int) -> list[CommodityRow]:
    with pymupdf.open(path) as pdf:
        page = pdf[page_number - 1]
        text = fix_glyphs(page.get_text("text", sort=True))
        for t in page.find_tables().tables:
            if rows := parse_rows(_cells(page, t), text):
                return rows
    return []
