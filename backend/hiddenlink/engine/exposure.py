"""Hidden-link measures over evidence-backed exposures."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Exposure:
    symbol: str
    type: str                         # commodity | currency | interest_rate | customer | group
    factor: str
    direction: int | None = None      # +1 gains, -1 loses when the factor rises, None = not stated
    materiality: float | None = None  # disclosed exposure / revenue, capped to [0, 1]
    hedged: float | None = None       # share hedged [0, 1]; None = not disclosed (never assumed zero)
    evidence_id: str = ""


@dataclass(frozen=True)
class HiddenLink:
    factor: str
    type: str
    breadth: float                    # B_f: portfolio weight touched
    hidden: float                     # H_f = B_f * (1 - largest sector share)
    holdings: dict[str, float]
    sectors: dict[str, float]         # sector share of breadth
    net: float | None                 # N_f over fully disclosed rows; None if there are none
    net_coverage: float               # share of breadth with full disclosure
    evidence_ids: tuple[str, ...]
    common: float = 0.0               # c_f: share of the companies read that disclose this factor

    @property
    def score(self) -> float:
        """S_f = H_f * (1 - c_f), used for ranking. A risk that nearly every company reports (interest rates: accounting
        rules require the note) says little about this portfolio; one that few report (crude oil) says a lot."""
        return self.hidden * (1 - self.common)


def hidden_link(factor: str, exposures: list[Exposure], weights: dict[str, float],
                sectors: dict[str, str], common: float = 0.0) -> HiddenLink | None:
    rows = [e for e in exposures if e.factor == factor and weights.get(e.symbol, 0) > 0]
    if not rows:
        return None
    held = {e.symbol: weights[e.symbol] for e in rows}   # a holding counts once, however many disclosures
    breadth = sum(held.values())
    by_sector: dict[str, float] = {}
    for s, w in held.items():
        sec = sectors.get(s, "Unknown")
        by_sector[sec] = by_sector.get(sec, 0.0) + w
    shares = {k: v / breadth for k, v in by_sector.items()}
    hidden = 0.0 if len(shares) == 1 else breadth * (1 - max(shares.values()))

    net, covered = 0.0, set()
    for e in rows:
        if None not in (e.direction, e.materiality, e.hedged):
            net += weights[e.symbol] * e.direction * min(max(e.materiality, 0.0), 1.0) * (1 - e.hedged)
            covered.add(e.symbol)
    return HiddenLink(factor, rows[0].type, breadth, hidden, held, shares,
                      net if covered else None, sum(held[s] for s in covered) / breadth,
                      tuple(dict.fromkeys(e.evidence_id for e in rows if e.evidence_id)), common)


def commonness(exposures: list[Exposure], companies: int | None = None) -> dict[str, float]:
    """c_f: share of the companies read that disclose each factor. `exposures` must cover every company read, not only
    the portfolio's. `companies` is how many were read; by default, those with at least one exposure."""
    who: dict[str, set[str]] = {}
    for e in exposures:
        who.setdefault(e.factor, set()).add(e.symbol)
    n = companies or len({e.symbol for e in exposures})
    return {f: min(len(s) / n, 1.0) for f, s in who.items()} if n else {}


def all_hidden_links(exposures: list[Exposure], weights: dict[str, float], sectors: dict[str, str],
                     min_holdings: int = 2, companies: int | None = None) -> list[HiddenLink]:
    c = commonness(exposures, companies)
    out = [hidden_link(f, exposures, weights, sectors, c[f]) for f in sorted(c)]
    return sorted((h for h in out if h and len(h.holdings) >= min_holdings),
                  key=lambda h: (-h.score, -h.hidden, -h.breadth, h.factor))


def graph_coverage(weights: dict[str, float], covered: set[str], unknown: float = 0.0) -> float:
    """Share of the invested portfolio whose company disclosures have been read."""
    total = sum(weights.values()) + unknown
    return sum(w for s, w in weights.items() if s in covered) / total if total > 0 else 0.0
