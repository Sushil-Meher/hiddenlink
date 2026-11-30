"""Turns a portfolio into one analysis. The API, the web app and the chat tools all read from here, so they cannot disagree."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import combinations

import pandas as pd

from . import store
from .data import prices
from .docs.evidence import factors
from .engine import graph, insights, risk
from .engine.exposure import all_hidden_links, graph_coverage
from .engine.health import health_score
from .engine.portfolio import Holding, LookThrough, PortfolioError, fund_overlap, look_through, value_weights
from .engine.stress import SCENARIOS, replay
from .universe import universe

WINDOW = 3 * 252
MIN_DAYS = 252
MIN_COVERAGE = 0.5      # below this, too little is known to score that part of portfolio health


@lru_cache
def benchmark_kind() -> str:
    """'total return' when the Nifty total-return files are loaded, else 'price' (dividends left out)."""
    return "total return" if {"NIFTY50_TRI", "NIFTY500_TRI"} <= set(prices.load().columns) else "price"


@lru_cache
def _returns() -> pd.DataFrame:
    stocks = list(universe()["symbol"])
    if benchmark_kind() == "total return":
        r = prices.returns([*stocks, "NIFTY50_TRI", "NIFTY500_TRI"])
        return r.rename(columns={"NIFTY50_TRI": "NIFTY50", "NIFTY500_TRI": "NIFTY500"})
    return prices.returns([*stocks, "NIFTY50", "NIFTY500"])


@lru_cache
def _last_close() -> dict[str, float]:
    close = prices.load("close")[list(universe()["symbol"])].ffill()
    return close.iloc[-1].to_dict()


@lru_cache
def data_date() -> str:
    return str(_returns().index[-1].date())


@dataclass
class Analysis:
    weights: dict[str, float]          # as held
    lt: LookThrough
    unpriced: list[str]
    sectors: dict[str, float]
    groups: dict[str, float]
    risk: dict | None
    price_coverage: float
    benchmarks: dict[str, dict]
    links: list
    coverage: float
    overlaps: list[tuple[str, str, float]]
    health: dict
    insights: list

    def to_dict(self) -> dict:
        return asdict(self)


def _sector_of(symbol: str) -> str:
    u = universe()
    if symbol in u.index:
        return u.loc[symbol, "sector"]
    for f in store.funds().values():
        if s := f.get("sectors", {}).get(symbol):
            return s
    return "Unknown"


def _sum_by(weights: dict[str, float], key) -> dict[str, float]:
    out: dict[str, float] = {}
    for s, w in weights.items():
        out[key(s)] = out.get(key(s), 0.0) + w
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def validate(holdings: list[Holding]) -> None:
    known, f = set(universe().index), store.funds()
    for h in holdings:
        if h.kind == "fund" and h.id not in f:
            raise PortfolioError(f"Fund {h.id} is not available. Available funds: {', '.join(sorted(f)) or 'none yet'}")
        if h.kind == "stock" and h.id not in known:
            raise PortfolioError(f"Stock {h.id} is not in the covered list")


def analyse(holdings: list[Holding]) -> Analysis:
    f, u = store.funds(), universe()
    px = {**_last_close(), **{k: v["nav"] for k, v in f.items() if v.get("nav")}}
    weights, unpriced = value_weights(holdings, px)
    kinds = {h.id: h.kind for h in holdings}
    lt = look_through(weights, kinds, {k: v["holdings"] for k, v in f.items()})

    sectors = _sum_by(lt.weights, _sector_of)
    groups = _sum_by(lt.weights, lambda s: u.loc[s, "group"] if s in u.index else "")
    groups.pop("", None)

    priced = {s: w for s, w in lt.weights.items() if s in u.index}
    invested = sum(lt.weights.values()) + lt.unknown
    cov_px = sum(priced.values()) / invested if invested > 0 else 0.0
    r_all = _returns().iloc[-WINDOW:]
    risk_out, bench, div = None, {}, None
    if priced:
        p = risk.portfolio_returns(r_all, priced)
        if len(p) >= MIN_DAYS:
            var95, es95 = risk.var_es(p, 0.95)
            var99, es99 = risk.var_es(p, 0.99)
            div = risk.diversification_ratio_sq(r_all, priced)
            risk_out = {"days": len(p), "from": str(p.index[0].date()), "to": str(p.index[-1].date()),
                        "volatility": risk.annual_volatility(p), "ewma_volatility": risk.ewma_volatility(p),
                        "max_drawdown": risk.max_drawdown(p), "var95": var95, "es95": es95, "var99": var99, "es99": es99,
                        "var95_filtered": risk.var_filtered(p, 0.95), "var99_filtered": risk.var_filtered(p, 0.99),
                        "cagr": risk.cagr(p), "diversification_ratio_sq": div,
                        "hhi": risk.hhi(priced), "effective_holdings": risk.effective_holdings(priced),
                        "contributions": risk.risk_contributions(r_all, priced),
                        "correlation": _correlation(r_all, priced)}
            bench = {b: risk.compare(p, r_all[b]) for b in ("NIFTY50", "NIFTY500")}

    exp = graph.with_derived(store.exposures())
    sec_map = {s: _sector_of(s) for s in lt.weights}
    covered = store.covered()
    links = all_hidden_links(exp, lt.weights, sec_map, companies=len(covered))
    coverage = graph_coverage(lt.weights, covered, lt.unknown)
    held_funds = [i for i, k in kinds.items() if k == "fund" and i in weights]
    overlaps = sorted(((a, b, fund_overlap(f[a]["holdings"], f[b]["holdings"])) for a, b in combinations(sorted(held_funds), 2)),
                      key=lambda x: -x[2])
    health = _health(lt, div if cov_px >= MIN_COVERAGE else None, risk_out if cov_px >= MIN_COVERAGE else None,
                     links, coverage, overlaps)
    names = u["name"].to_dict()
    ins = insights.build(weights=lt.weights, names=names, sectors=sectors, groups=groups, links=links, overlaps=overlaps,
                         coverage=coverage, unknown=lt.unknown, unpriced=unpriced, via_fund=lt.via_fund, direct=lt.direct,
                         comparison=bench.get("NIFTY500"))
    return Analysis(weights, lt, unpriced, sectors, groups, risk_out, cov_px, bench, links, coverage, overlaps,
                    health, ins)


def _correlation(r: pd.DataFrame, weights: dict[str, float], top: int = 12) -> dict:
    syms = sorted(weights, key=lambda s: -weights[s])[:top]
    return {"symbols": syms, "matrix": r[syms].dropna().corr().round(3).to_numpy().tolist()}


def graph_view(holdings: list[Holding]) -> dict:
    """Nodes and edges for the portfolio's exposure graph. Edges made by our own rule are marked derived."""
    a, u, ev = analyse(holdings), universe(), store.evidence()
    held = {s: w for s, w in a.lt.weights.items() if s in u.index}
    exp = [e for e in store.exposures() if e.symbol in held]
    links = {h.factor: h for h in a.links}
    f = factors()
    used = {e.factor for e in exp}
    parents = {f[x]["parent"] for x in used if f.get(x, {}).get("parent")}
    nodes = [{"id": s, "kind": "holding", "label": u.loc[s, "name"], "weight": w, "sector": u.loc[s, "sector"],
              "read": s in store.covered()} for s, w in sorted(held.items(), key=lambda kv: -kv[1])]
    for x in sorted(used | parents):
        h = links.get(x)
        nodes.append({"id": x, "kind": "factor", "label": f[x]["label"], "type": f[x]["type"], "breadth": h.breadth if h else None,
                      "hidden": h.hidden if h else 0.0, "score": h.score if h else 0.0, "common": h.common if h else None,
                      "holdings": len(h.holdings) if h else 1, "disclosed": x in used})
    edges = [{"source": e.symbol, "target": e.factor, "derived": False, "evidence_id": e.evidence_id, "direction": e.direction,
              "hedged": e.hedged, "materiality": e.materiality,
              "grade": ev[e.evidence_id].method.split(":")[0] if e.evidence_id in ev else None} for e in exp]
    edges += [{"source": x, "target": f[x]["parent"], "derived": True, "evidence_id": None, "direction": None, "hedged": None,
               "materiality": None, "grade": None} for x in sorted(used) if f.get(x, {}).get("parent")]
    return {"nodes": nodes, "edges": edges, "coverage": a.coverage,
            "unread": [s for s in held if s not in store.covered()]}


def _health(lt: LookThrough, div, risk_out, links, coverage: float, overlaps) -> dict:
    """Missing data must never earn points, so shares are taken over identified stocks only (an unknown fund does not
    make the rest look spread out) and a part with under half the portfolio known is not scored."""
    known = sum(lt.weights.values())
    if known <= 0:
        return {"score": None, "parts": [], "note": "No identified stocks, so portfolio health cannot be scored"}
    shares = [w / known for w in lt.weights.values()]
    score, parts = health_score(
        diversification=div, largest_stock=max(shares), hhi=sum(x * x for x in shares),
        max_hidden=max((h.score for h in links), default=0.0) if coverage >= MIN_COVERAGE else None,
        volatility=risk_out["volatility"] if risk_out else None, max_drawdown=risk_out["max_drawdown"] if risk_out else None,
        max_fund_overlap=overlaps[0][2] if overlaps else None)
    unscored = [p.name for p in parts if p.points is None]
    return {"score": score, "parts": [asdict(p) for p in parts],
            "note": f"Not scored, too little is known: {', '.join(unscored)}" if unscored else None}


def growth(holdings: list[Holding]) -> dict:
    """Growth of 100 for today's weights and both indices, plus drawdown, on common dates."""
    a = analyse(holdings)
    priced = {s: w for s, w in a.lt.weights.items() if s in universe().index}
    if not priced:
        return {"dates": [], "portfolio": [], "NIFTY50": [], "NIFTY500": [], "drawdown": []}
    r = _returns().iloc[-WINDOW:]
    df = pd.concat([risk.portfolio_returns(r, priced), r[["NIFTY50", "NIFTY500"]]], axis=1, join="inner").dropna()
    g = 100 * (1 + df).cumprod()
    return {"dates": [str(d.date()) for d in g.index], "portfolio": g["portfolio"].round(2).tolist(),
            "NIFTY50": g["NIFTY50"].round(2).tolist(), "NIFTY500": g["NIFTY500"].round(2).tolist(),
            "drawdown": risk.drawdown_series(df["portfolio"]).round(4).tolist()}


def stress(holdings: list[Holding], scenario: str) -> dict:
    if scenario not in SCENARIOS:
        raise PortfolioError(f"Unknown scenario. Choose from: {', '.join(SCENARIOS)}")
    out = replay(prices.load(), analyse(holdings).lt.weights, scenario)
    out["note"] = "Replays past prices with today's weights. It is not a forecast."
    return out
