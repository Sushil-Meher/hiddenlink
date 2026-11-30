"""E5: does the health score say anything about future risk? Score random portfolios with only the data available on a
past date, then measure their volatility and worst fall over the next six months. A useful score should rank risky
portfolios low. It must also beat, or add to, simple baselines: the concentration index alone and past volatility alone.

  python scripts/eval_e5.py [--unweighted]

The hidden-link part uses the app's ranking score, which discounts risks that most companies report. --unweighted uses
the plain cross-sector score instead, as the first run of this test did, and writes e5_unweighted.json.

Six start dates (each reported on its own, since portfolios share stocks). Before the FY2024-25 reports were
published, the score leaves out the hidden-link part, so it only uses what was known then. Disclosures: the frozen store.
Also: the score should be stable when weights move by up to 20%.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata, spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink import service  # noqa: E402
from hiddenlink.data import prices  # noqa: E402
from hiddenlink.engine import graph, risk  # noqa: E402
from hiddenlink.engine.exposure import Exposure, all_hidden_links  # noqa: E402
from hiddenlink.engine.health import health_score  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

AS_OF = ["2024-03-28", "2024-09-30", "2025-03-28", "2025-09-30", "2026-03-31", "2026-05-15"]
PUBLISHED = "2025-08-31"           # FY2024-25 reports are out by then; earlier dates are scored without the hidden-link part
AHEAD = 126                        # trading days, about six months
N = 1000
UNWEIGHTED = "--unweighted" in sys.argv
rng = np.random.default_rng(20261127)


def exposures() -> list[Exposure]:
    raw = json.loads((ROOT / "data/processed/eval/frozen_v1/exposures.json").read_text(encoding="utf-8"))
    return graph.with_derived([Exposure(**{k: e[k] for k in Exposure.__dataclass_fields__ if k in e}) for e in raw])


def portfolios() -> list[dict[str, float]]:
    syms = list(universe().index)
    out = []
    for _ in range(N):
        k = int(rng.integers(3, 13))
        pick = rng.choice(syms, size=k, replace=False)
        w = rng.dirichlet(np.ones(k))
        out.append({s: float(x) for s, x in zip(pick, w, strict=True)})
    return out


def partial_spearman(x, y, z) -> float:
    """Rank correlation of x and y after removing what z explains in both."""
    rx, ry, rz = (rankdata(v) for v in (x, y, z))
    res = lambda a: a - np.polyval(np.polyfit(rz, a, 1), rz)  # noqa: E731
    return float(np.corrcoef(res(rx), res(ry))[0, 1])


def boot_ci(x, y, n=2000) -> list[float]:
    x, y = np.asarray(x), np.asarray(y)
    vals = []
    for _ in range(n):
        i = rng.integers(0, len(x), len(x))
        vals.append(spearmanr(x[i], y[i]).statistic)
    return [round(float(np.quantile(vals, 0.025)), 3), round(float(np.quantile(vals, 0.975)), 3)]


def health(w: dict[str, float], past: pd.DataFrame, exp, sectors, known_links: bool) -> tuple[float, float, float]:
    """The app's health score from data up to the start date only. Also returns the score without its price-risk part,
    and past volatility (a baseline)."""
    p = risk.portfolio_returns(past, w)
    vol, dd = risk.annual_volatility(p), risk.max_drawdown(p)
    links = all_hidden_links(exp, w, sectors, companies=len(sectors))
    hidden = max((h.hidden if UNWEIGHTED else h.score for h in links), default=0.0) if known_links else None
    score, parts = health_score(diversification=risk.diversification_ratio_sq(past, w), largest_stock=max(w.values()),
                                hhi=risk.hhi(w), max_hidden=hidden, volatility=vol, max_drawdown=dd, max_fund_overlap=None)
    known = [x for x in parts if x.points is not None and x.name != "risk_drawdown"]
    return score, sum(x.points for x in known) / sum(x.out_of for x in known) * 100, vol


def main() -> None:
    R = prices.returns(list(universe().index))    # stocks only: history from 2019 (the index files start in 2023)
    stocks = list(universe().index)
    exp = exposures()
    sectors = {s: service._sector_of(s) for s in stocks}
    ports = portfolios()
    results = {}
    for t in AS_OF:
        past = R.loc[:t].iloc[-service.WINDOW:]
        future = R.loc[t:].iloc[1:AHEAD + 1]
        known_links = t >= PUBLISHED
        rows = []
        for w in ports:
            score, structure, vol = health(w, past, exp, sectors, known_links)
            f = risk.portfolio_returns(future, w)
            rows.append({"health": score, "health_without_price_risk": structure, "hhi": risk.hhi(w), "past_vol": vol,
                         "future_vol": risk.annual_volatility(f), "future_worst_fall": abs(risk.max_drawdown(f))})
        d = pd.DataFrame(rows)
        out = {"from": str(future.index[0].date()), "to": str(future.index[-1].date()), "portfolios": len(d),
               "hidden_links_used": known_links}
        for target in ("future_vol", "future_worst_fall"):
            out[target] = {
                # Expected signs: health and health_without_price_risk negative (healthier = less risk); hhi, past_vol positive.
                name: {"spearman": round(float(spearmanr(d[name], d[target]).statistic), 3), "ci95": boot_ci(d[name], d[target])}
                for name in ("health", "health_without_price_risk", "hhi", "past_vol")}
            out[target]["health_beyond_past_vol"] = round(partial_spearman(d["health"], d[target], d["past_vol"]), 3)
            out[target]["structure_beyond_past_vol"] = round(
                partial_spearman(d["health_without_price_risk"], d[target], d["past_vol"]), 3)
        results[t] = out
    # Stability: move every weight by a random factor in [0.8, 1.2], renormalise, and compare the rankings.
    t = "2025-09-30"
    past = R.loc[:t].iloc[-service.WINDOW:]
    base = [health(w, past, exp, sectors, True)[0] for w in ports]
    moved = []
    for w in ports:
        x = {s: v * rng.uniform(0.8, 1.2) for s, v in w.items()}
        tot = sum(x.values())
        moved.append(health({s: v / tot for s, v in x.items()}, past, exp, sectors, True)[0])
    results["stability_weights_plus_minus_20pct"] = {"as_of": t, "spearman": round(float(spearmanr(base, moved).statistic), 4),
                                                     "target": 0.9}
    summary = {}
    for target in ("future_vol", "future_worst_fall"):
        summary[target] = {name: [results[d][target][name]["spearman"] for d in AS_OF]
                           for name in ("health", "health_without_price_risk", "hhi", "past_vol")}
        summary[target]["health_better_than_hhi_dates"] = sum(
            -results[d][target]["health"]["spearman"] > results[d][target]["hhi"]["spearman"] for d in AS_OF)
        summary[target]["health_better_than_past_vol_dates"] = sum(
            -results[d][target]["health"]["spearman"] > results[d][target]["past_vol"]["spearman"] for d in AS_OF)
    results["summary"] = summary
    results["note"] = ("Spearman rank correlations over random portfolios of 3-12 of the 30 stocks. A good health score has a "
                       "negative correlation with future volatility and future worst fall. 'beyond past vol' is the partial rank "
                       "correlation after removing what past volatility already explains.")
    results["hidden_link_score"] = "cross-sector score, not weighted" if UNWEIGHTED else "weighted by how uncommon the risk is"
    name = "e5_unweighted.json" if UNWEIGHTED else "e5.json"
    (ROOT / "data/processed/eval" / name).write_text(json.dumps(results, indent=1), encoding="utf-8")
    for t in AS_OF:
        r = results[t]
        print(t, r["from"], "->", r["to"], "links" if r["hidden_links_used"] else "no links")
        for target in ("future_vol", "future_worst_fall"):
            print("  ", target, {k: v if isinstance(v, float) else v["spearman"] for k, v in r[target].items()})
    print("stability", results["stability_weights_plus_minus_20pct"])
    print(json.dumps(results["summary"], indent=1))


if __name__ == "__main__":
    main()
