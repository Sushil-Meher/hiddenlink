"""Portfolio parsing, valuation weights and mutual-fund look-through.

Rule: anything not identified is kept as 'unknown', never dropped and never treated as safe.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field

MAX_ROWS = 500
UNKNOWN = "UNKNOWN"
CASH = "CASH"


class PortfolioError(ValueError):
    """Raised with a message that is safe to show to the user."""


@dataclass(frozen=True)
class Holding:
    id: str            # symbol or fund code
    kind: str          # "stock" | "fund" | "cash"
    quantity: float
    cost: float | None = None   # average cost per unit


@dataclass
class LookThrough:
    weights: dict[str, float]                                            # stock -> total weight
    direct: dict[str, float] = field(default_factory=dict)
    via_fund: dict[str, dict[str, float]] = field(default_factory=dict)  # stock -> {fund: weight}
    unknown: float = 0.0                                                 # weight we cannot identify
    cash: float = 0.0


def parse_csv(text: str) -> list[Holding]:
    """Columns: id, kind, quantity[, cost]. Duplicate rows for one id are merged at weighted cost."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    cols = [c.strip().lower() for c in (reader.fieldnames or [])]
    if missing := {"id", "kind", "quantity"} - set(cols):
        raise PortfolioError(f"Missing column(s): {', '.join(sorted(missing))}")
    reader.fieldnames = cols
    merged: dict[str, Holding] = {}
    for n, row in enumerate(reader, start=2):
        if n > MAX_ROWS + 1:
            raise PortfolioError(f"Too many rows (limit {MAX_ROWS})")
        id_ = (row.get("id") or "").strip().upper()
        kind = (row.get("kind") or "").strip().lower()
        if not id_ and not kind:
            continue
        if kind not in {"stock", "fund", "cash"}:
            raise PortfolioError(f"Row {n}: kind must be stock, fund or cash")
        if not id_:
            raise PortfolioError(f"Row {n}: id is empty")
        qty = _number(row.get("quantity"), n, "quantity")
        if qty is None or qty <= 0:
            raise PortfolioError(f"Row {n}: quantity must be greater than zero")
        cost = _number(row.get("cost"), n, "cost")
        if cost is not None and cost < 0:
            raise PortfolioError(f"Row {n}: cost cannot be negative")
        old = merged.get(id_)
        if old and old.kind != kind:
            raise PortfolioError(f"Row {n}: {id_} appears as both {old.kind} and {kind}")
        if old:
            total = old.quantity + qty
            avg = None if old.cost is None or cost is None else (old.cost * old.quantity + cost * qty) / total
            merged[id_] = Holding(id_, kind, total, avg)
        else:
            merged[id_] = Holding(id_, kind, qty, cost)
    if not merged:
        raise PortfolioError("The portfolio is empty")
    return list(merged.values())


def _number(raw, row: int, name: str) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        x = float(str(raw).replace(",", "").strip())
    except ValueError:
        raise PortfolioError(f"Row {row}: {name} is not a number") from None
    if not math.isfinite(x):
        raise PortfolioError(f"Row {row}: {name} is not a number")
    return x


def value_weights(holdings: list[Holding], prices: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """Market-value weights. Returns weights and the ids that could not be priced."""
    values, unpriced = {}, []
    for h in holdings:
        p = 1.0 if h.kind == "cash" else prices.get(h.id)
        if p is None or not p > 0:
            unpriced.append(h.id)
        else:
            values[h.id] = values.get(h.id, 0.0) + h.quantity * p
    total = sum(values.values())
    if total <= 0:
        raise PortfolioError("None of the holdings could be priced")
    return {k: v / total for k, v in values.items()}, unpriced


def look_through(weights: dict[str, float], kinds: dict[str, str],
                 funds: dict[str, dict[str, float]]) -> LookThrough:
    """w_i = direct_i + sum_k fund_k * holding_ik. funds[k] maps stock -> fraction of fund k."""
    out = LookThrough(weights={})
    for id_, w in weights.items():
        kind = kinds[id_]
        if kind == "cash":
            out.cash += w
        elif kind == "stock":
            out.direct[id_] = out.direct.get(id_, 0.0) + w
            out.weights[id_] = out.weights.get(id_, 0.0) + w
        else:
            book = funds.get(id_)
            if not book:
                out.unknown += w
                continue
            known = sum(book.values())
            if known > 1.0 + 1e-6 or any(x < 0 for x in book.values()):
                raise PortfolioError(f"Fund {id_}: holding weights are invalid (sum {known:.4f})")
            for s, f in book.items():
                if s == CASH:
                    out.cash += w * f
                elif s == UNKNOWN:
                    out.unknown += w * f
                else:
                    out.weights[s] = out.weights.get(s, 0.0) + w * f
                    out.via_fund.setdefault(s, {})[id_] = w * f
            out.unknown += w * max(0.0, 1.0 - known)
    return out


def fund_overlap(a: dict[str, float], b: dict[str, float]) -> float:
    """Sum of minimum weights over identified stocks."""
    return sum(min(a[s], b[s]) for s in a.keys() & b.keys() if s not in (CASH, UNKNOWN))
