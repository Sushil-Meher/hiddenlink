"""Tools the chat model may call. Each returns facts: short sentences with numbers already calculated and formatted.

The model only chooses tools and words the answer; it must cite fact ids, and the verifier checks every number against them.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .. import service, store
from ..docs.evidence import factors, match_factor
from ..engine import graph
from ..engine.portfolio import Holding
from ..engine.stress import SCENARIOS
from ..universe import universe
from . import search


@dataclass
class Fact:
    id: str
    text: str
    evidence: list[str] = field(default_factory=list)
    caveat: bool = False      # always shown with the answer


@dataclass
class Context:
    holdings: list[Holding]
    facts: dict[str, Fact] = field(default_factory=dict)
    used: list[dict] = field(default_factory=list)

    def add(self, text: str, evidence: list[str] | None = None, caveat: bool = False) -> Fact:
        for f in self.facts.values():
            if f.text == text:
                return f
        f = Fact(f"F{len(self.facts) + 1}", text, evidence or [], caveat)
        self.facts[f.id] = f
        return f


def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def moved(x: float) -> str:
    return f"fell {pct(-x)}" if x < 0 else f"rose {pct(x)}"


def _name(s: str) -> str:
    u = universe()
    return f"{u.loc[s, 'name']} ({s})" if s in u.index else s


def _symbol(text: str) -> str | None:
    t = (text or "").strip().lower()
    for s, r in universe().iterrows():
        if t in (s.lower(), r["name"].lower()):
            return s
    hits = [s for s, r in universe().iterrows() if t and len(t) >= 3 and (t in r["name"].lower() or r["name"].lower() in t)]
    return hits[0] if len(hits) == 1 else None


def get_portfolio(ctx: Context) -> list[Fact]:
    a = service.analyse(ctx.holdings)
    out = [ctx.add(f"{_name(s)} is {pct(w)} of the portfolio after looking through funds") for s, w in
           sorted(a.lt.weights.items(), key=lambda kv: -kv[1])[:12]]
    out += [ctx.add(f"{k} sector is {pct(w)} of the portfolio") for k, w in list(a.sectors.items())[:8]]
    out += [ctx.add(f"{k} business group is {pct(w)} of the portfolio") for k, w in a.groups.items()]
    if a.lt.unknown > 0.0005:
        out.append(ctx.add(f"{pct(a.lt.unknown)} of the portfolio could not be identified"))
    h = a.health
    if h["score"] is not None:
        out.append(ctx.add(f"Portfolio health score is {h['score']} out of 100"))
        out += [ctx.add(f"Health score part {p['name'].replace('_', ' ')}: {p['points']} of {p['out_of']} points. {p['reason']}")
                for p in h["parts"] if p["points"] is not None]
    if h["note"]:
        out.append(ctx.add(h["note"]))
    return out


def get_risk_metrics(ctx: Context) -> list[Fact]:
    a = service.analyse(ctx.holdings)
    r = a.risk
    if not r:
        return [ctx.add("There is not enough price history to measure risk")]
    out = [ctx.add(t) for t in (
        f"Risk is measured from {r['from']} to {r['to']} over {r['days']} trading days with today's weights",
        f"Annual volatility is {pct(r['volatility'])}", f"Current volatility forecast (EWMA) is {pct(r['ewma_volatility'])}",
        f"The worst fall (maximum drawdown) was {pct(-r['max_drawdown'])}",
        f"One-day 95% VaR is {pct(r['var95'], 2)} and expected shortfall is {pct(r['es95'], 2)}",
        f"One-day 99% VaR is {pct(r['var99'], 2)} and expected shortfall is {pct(r['es99'], 2)}",
        f"Adjusted for current volatility (filtered historical), one-day VaR is {pct(r['var95_filtered'], 2)} at 95% and "
        f"{pct(r['var99_filtered'], 2)} at 99%",
        f"Annualised return over the period was {pct(r['cagr'])}",
        f"Diversification ratio squared is {r['diversification_ratio_sq']:.2f}, where 1 means none",
        f"The portfolio behaves like {r['effective_holdings']:.1f} equally sized holdings")]
    out += [ctx.add(f"{_name(s)} contributes {pct(v)} of portfolio variance") for s, v in
            sorted(r["contributions"].items(), key=lambda kv: -kv[1])[:5]]
    if a.price_coverage < 0.999:
        out.append(ctx.add(f"These figures cover the {pct(a.price_coverage)} of the portfolio that has prices", caveat=True))
    return out


def get_benchmark_comparison(ctx: Context, benchmark: str = "NIFTY500") -> list[Fact]:
    b = "NIFTY50" if "500" not in benchmark and "50" in benchmark else "NIFTY500"
    c = service.analyse(ctx.holdings).benchmarks.get(b)
    if not c:
        return [ctx.add("There is not enough price history for a comparison")]
    n = "Nifty 50" if b == "NIFTY50" else "Nifty 500"
    return [ctx.add(t) for t in (
        f"Over {c['days']} trading days the portfolio returned {pct(c['portfolio_cagr'])} a year against {pct(c['benchmark_cagr'])} for the {n} {service.benchmark_kind()} index",
        f"Portfolio volatility was {pct(c['portfolio_vol'])} against {pct(c['benchmark_vol'])} for the {n}",
        f"Beta to the {n} is {c['beta']:.2f}, correlation {c['correlation']:.2f}, tracking error {pct(c['tracking_error'])}",
        f"The worst fall was {pct(-c['portfolio_max_drawdown'])} against {pct(-c['benchmark_max_drawdown'])} for the {n}")]


def get_fund_overlap(ctx: Context) -> list[Fact]:
    o = service.analyse(ctx.holdings).overlaps
    if not o:
        return [ctx.add("The portfolio holds fewer than two funds, so there is no overlap to measure")]
    f = store.funds()
    return [ctx.add(f"{f[a]['name']} and {f[b]['name']} overlap by {pct(v)}") for a, b, v in o]


def get_shared_exposures(ctx: Context, factor: str = "") -> list[Fact]:
    a = service.analyse(ctx.holdings)
    want = match_factor(factor) if factor else None
    out = []
    if a.coverage < 0.999:
        out.append(ctx.add(f"Company disclosures have been read for {pct(a.coverage)} of the portfolio; the rest is unknown, not safe", caveat=True))
    links = [x for x in a.links if not want or x.factor == want]
    for x in links[:8]:
        label = factors().get(x.factor, {}).get("label", x.factor)
        who = ", ".join(_name(s) for s in sorted(x.holdings))
        out.append(ctx.add(f"{len(x.holdings)} holdings share {label} exposure: {who}. Together they are {pct(x.breadth)} of the portfolio "
                           f"across {len(x.sectors)} sectors; {pct(x.common)} of the companies read report this risk; "
                           f"hidden link score {x.score:.2f}", list(x.evidence_ids)))
    if want and not links:
        single = [e for e in graph.with_derived(store.exposures()) if e.factor == want and a.lt.weights.get(e.symbol, 0) > 0]
        label = factors()[want]["label"]
        if single:
            out.append(ctx.add(f"Only one holding, {_name(single[0].symbol)}, discloses {label} exposure, so it is not shared", [single[0].evidence_id]))
        else:
            out.append(ctx.add(f"No holding whose report has been read discloses {label} exposure"))
    if not want and not links:
        out.append(ctx.add("No shared exposure was found among the holdings whose reports have been read"))
    return out


def trace_exposure_path(ctx: Context, company: str = "", factor: str = "") -> list[Fact]:
    s, f = _symbol(company), match_factor(factor)
    if not s or not f:
        return [ctx.add("That company or risk factor was not recognised")]
    if s not in store.covered():
        return [ctx.add(f"The annual report of {_name(s)} has not been read, so this is unknown")]
    steps = graph.trace(graph.build(store.exposures()), s, f)
    label = factors()[f]["label"]
    if not steps:
        return [ctx.add(f"{_name(s)} does not disclose a link to {label} in the report that was read")]
    out, ev = [], store.evidence()
    for st in steps:
        if st["derived"]:
            a, b = factors()[st["from"]]["label"], factors()[st["to"]]["label"]
            out.append(ctx.add(f"{a} is linked to {b} by our own rule, not by a company statement"))
        else:
            for e in st["evidence"]:
                if e in ev:
                    out.append(ctx.add(f'{_name(s)}, page {ev[e].page} of {ev[e].document}: "{ev[e].quote}"', [e]))
    return out


def search_filings(ctx: Context, query: str = "", company: str = "") -> list[Fact]:
    s = _symbol(company) if company else None
    if company and not s:
        return [ctx.add(f"No covered company matches the name given: {company[:40]}")]
    if s and s not in store.covered():
        return [ctx.add(f"The annual report of {_name(s)} has not been read, so this is unknown")]
    hits = search.find(query, s, k=4)
    if not hits:
        return [ctx.add("No passage in the reports that have been read matches this question")]
    return [ctx.add(f'{_name(h.symbol)}, page {h.page} of {h.document}: "{h.text}"', [h.id]) for h in hits]


def run_stress_test(ctx: Context, scenario: str = "covid_crash_2020") -> list[Fact]:
    if scenario not in SCENARIOS:
        return [ctx.add("Available stress tests: " + "; ".join(v[2] for v in SCENARIOS.values()))]
    r = service.stress(ctx.holdings, scenario)
    if r["return"] is None:
        return [ctx.add("No holding has prices for that period")]
    out = [ctx.add(f"In a replay of {r['label']}, today's portfolio {moved(r['return'])}, covering {pct(r['covered'])} of the stocks. "
                   "This is a replay of the past, not a forecast")]
    out += [ctx.add(f"{_name(s)} {moved(v)} in {r['label']}") for s, v in sorted(r["by_holding"].items(), key=lambda kv: kv[1])[:3]]
    return out


def _t(fn: Callable, desc: str, **props) -> dict:
    return {"type": "function", "function": {"name": fn.__name__, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()}, "required": list(props)}}}


SPECS = [
    _t(get_portfolio, "Holdings after looking through funds, sector and group weights, health score and its parts"),
    _t(get_risk_metrics, "Volatility, drawdown, VaR, return, diversification and which holdings contribute most risk"),
    _t(get_benchmark_comparison, "Return, beta and risk against an index", benchmark="NIFTY50 or NIFTY500"),
    _t(get_fund_overlap, "How much the user's mutual funds hold the same stocks"),
    _t(get_shared_exposures, "Which holdings share a risk factor such as crude oil, US dollar or interest rates", factor="factor name, or empty for all"),
    _t(trace_exposure_path, "Show how one company is linked to one risk factor, with the source sentence", company="company name", factor="risk factor"),
    _t(search_filings, "Search annual report text for what a company says", query="what to look for", company="company name, or empty for all"),
    _t(run_stress_test, "Replay a past market fall with today's holdings", scenario=" | ".join(SCENARIOS)),
]
TOOLS = {s["function"]["name"]: globals()[s["function"]["name"]] for s in SPECS}


def run(ctx: Context, name: str, args: dict) -> list[Fact]:
    """Runs only known tools with only their declared text arguments. Anything else from the model is ignored."""
    spec = next((s for s in SPECS if s["function"]["name"] == name), None) if isinstance(name, str) else None
    if spec is None:
        ctx.used.append({"tool": str(name)[:40], "ok": False})
        return []
    allowed = spec["function"]["parameters"]["properties"]
    clean = {k: str(v)[:200] for k, v in args.items() if k in allowed} if isinstance(args, dict) else {}
    facts = TOOLS[name](ctx, **clean)
    ctx.used.append({"tool": name, "args": clean, "ok": True, "facts": [f.id for f in facts]})
    return facts
