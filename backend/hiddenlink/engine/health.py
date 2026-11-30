"""Transparent 0-100 health score. Each part returns its points and the reason in plain words.

The score is a diagnostic. Whether it predicts anything is tested in E5, not assumed here.
A part that cannot be measured is left out and the rest is rescaled, so missing data never earns points.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import HEALTH_WEIGHTS


@dataclass(frozen=True)
class Part:
    name: str
    points: float | None
    out_of: float
    reason: str


def _ramp(x: float, worst: float, best: float) -> float:
    """0 at worst, 1 at best, linear in between."""
    return min(1.0, max(0.0, (x - worst) / (best - worst)))


def health_score(*, diversification: float | None, largest_stock: float, hhi: float,
                 max_hidden: float | None, volatility: float | None, max_drawdown: float | None,
                 max_fund_overlap: float | None) -> tuple[float, list[Part]]:
    parts: list[Part] = []

    def add(name: str, score: float | None, reason: str) -> None:
        w = HEALTH_WEIGHTS[name]
        parts.append(Part(name, None if score is None else round(score * w, 2), w, reason))

    add("diversification", None if diversification is None else _ramp(diversification, 1, 3.5),
        "Not enough price history" if diversification is None else
        f"Diversification ratio is {diversification:.1f} (1 means none; all 30 stocks together reach about 3.4)")
    add("concentration", 0.5 * _ramp(largest_stock, 0.30, 0.08) + 0.5 * _ramp(hhi, 0.20, 0.05),
        f"Largest stock is {largest_stock:.0%}; concentration index {hhi:.3f}")
    add("hidden_links", None if max_hidden is None else _ramp(max_hidden, 0.30, 0.05),
        "Company disclosures not available" if max_hidden is None else
        f"Largest hidden-link score is {max_hidden:.2f} (a risk most companies report counts for little)")
    if volatility is None or max_drawdown is None:
        add("risk_drawdown", None, "Not enough price history")
    else:
        add("risk_drawdown", 0.5 * _ramp(volatility, 0.35, 0.12) + 0.5 * _ramp(max_drawdown, -0.45, -0.12),
            f"Volatility {volatility:.0%}, worst fall {abs(max_drawdown):.0%}")
    add("fund_overlap", None if max_fund_overlap is None else _ramp(max_fund_overlap, 0.70, 0.20),
        "Fewer than two funds held" if max_fund_overlap is None else
        f"Highest overlap between two funds is {max_fund_overlap:.0%}")

    known = [p for p in parts if p.points is not None]
    return round(100 * sum(p.points for p in known) / sum(p.out_of for p in known), 1), parts
