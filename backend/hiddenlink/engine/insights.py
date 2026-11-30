"""Rule-triggered insights. Every insight states the number, the threshold and why it fired. No language model is used.

Wording describes the portfolio. It never tells the user to buy, sell or hold.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import LIMITS
from ..docs.evidence import factors
from .exposure import HiddenLink


@dataclass(frozen=True)
class Insight:
    id: str
    severity: str              # high | medium | info
    title: str
    detail: str
    value: float | None
    threshold: float | None
    evidence_ids: tuple[str, ...] = ()


def _sev(value: float, limit: float) -> str:
    return "high" if value >= 1.5 * limit else "medium"


def build(*, weights: dict[str, float], names: dict[str, str], sectors: dict[str, float], groups: dict[str, float],
          links: list[HiddenLink], overlaps: list[tuple[str, str, float]], coverage: float, unknown: float,
          unpriced: list[str], via_fund: dict[str, dict[str, float]], direct: dict[str, float],
          comparison: dict | None) -> list[Insight]:
    out: list[Insight] = []
    for s, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        if w > LIMITS["single_stock"]:
            out.append(Insight(f"stock:{s}", _sev(w, LIMITS["single_stock"]), f"{names.get(s, s)} is {w:.0%} of the portfolio",
                               f"This is above the {LIMITS['single_stock']:.0%} single-stock limit used here.", w, LIMITS["single_stock"]))
        funds = via_fund.get(s, {})
        if direct.get(s, 0) > 0 and sum(funds.values()) >= 0.01:
            out.append(Insight(f"double:{s}", "medium", f"{names.get(s, s)} is held directly and through {len(funds)} fund(s)",
                               f"Direct {direct[s]:.1%} plus {sum(funds.values()):.1%} through funds gives {w:.1%} in total.",
                               w, None))
    for label, table, limit in (("sector", sectors, LIMITS["sector"]), ("business group", groups, LIMITS["group"])):
        for k, w in sorted(table.items(), key=lambda kv: -kv[1]):
            if k and w > limit:
                out.append(Insight(f"{label}:{k}", _sev(w, limit), f"{k} {label} is {w:.0%} of the portfolio",
                                   f"This is above the {limit:.0%} limit used here.", w, limit))
    for h in links:
        if h.score >= 0.05:
            label = factors().get(h.factor, {}).get("label", h.factor)
            hedge = ("" if h.net is None else f" Net exposure index {h.net:+.2f}, based on the {h.net_coverage:.0%} of it that "
                     "disclosed amount, direction and hedging.")
            out.append(Insight(f"link:{h.factor}", "high" if h.score >= 0.15 else "medium",
                               f"{len(h.holdings)} holdings in {len(h.sectors)} sectors share {label.lower()} exposure",
                               f"Together they are {h.breadth:.0%} of the portfolio and no single sector shows it. "
                               f"{h.common:.0%} of the companies read report this risk "
                               f"(hidden link score {h.score:.2f}).{hedge} Exposure is not a forecast of loss.",
                               h.score, 0.05, h.evidence_ids))
    for a, b, v in overlaps:
        if v > LIMITS["fund_overlap"]:
            out.append(Insight(f"overlap:{a}:{b}", _sev(v, LIMITS["fund_overlap"]), f"{a} and {b} overlap by {v:.0%}",
                               "They hold many of the same stocks in similar amounts.", v, LIMITS["fund_overlap"]))
    if comparison and comparison["portfolio_max_drawdown"] < comparison["benchmark_max_drawdown"] - 0.05:
        p, b = abs(comparison["portfolio_max_drawdown"]), abs(comparison["benchmark_max_drawdown"])
        out.append(Insight("drawdown", "medium", f"The worst fall was {p:.0%}, against {b:.0%} for the Nifty 500",
                           f"Measured over {comparison['days']} trading days with today's weights.", -p, -b))
    if unpriced:
        out.append(Insight("unpriced", "high", f"{len(unpriced)} holding(s) could not be priced",
                           "They are left out of every figure: " + ", ".join(unpriced), float(len(unpriced)), 0))
    if coverage < 0.999:
        out.append(Insight("coverage", "info", f"Company disclosures cover {coverage:.0%} of the portfolio",
                           f"The rest is not known to be safe. {unknown:.0%} could not be identified at all.", coverage, None))
    rank = {"high": 0, "medium": 1, "info": 2}
    return sorted(out, key=lambda i: rank[i.severity])
