"""E4: do the disclosed exposures show up in later market prices? An out-of-sample check that uses no labels.

For each market-priced risk factor, regress each company's daily stock return on the Nifty 500 and on the factor's
price change, over the weeks AFTER the FY2024-25 reports were published (July 2025 onward). If the extracted exposures
mean something, companies that disclose a factor should move with it more strongly (larger |t| on the factor) than
companies that do not. Significance comes from a permutation test that reshuffles which companies are "exposed",
within each factor, 10,000 times.

  python scripts/eval_e4.py [--store frozen|current]

Limits, stated up front: 30 companies, about 70 weeks, factors priced in dollars on foreign exchanges; interest rates and
coal have no usable Indian price series here, so they are not tested.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink.engine import graph  # noqa: E402
from hiddenlink.engine.exposure import Exposure  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

SERIES = {"crude_oil": "BRENT", "usd": "USDINR", "eur": "EURINR", "copper": "COPPER", "aluminium": "ALUMINIUM",
          "precious_metals": "GOLD", "natural_gas": "NATGAS"}
WINDOWS = {"after_reports": ("2025-07-01", "2026-11-25"), "before_reports": ("2023-07-01", "2025-03-31")}
# The sector whose business IS the factor. Leaving it out tests the hidden links only: does a tyre maker or an airline
# that discloses crude oil really move with crude, once the oil companies themselves are set aside?
HOME = {"crude_oil": "Oil and Gas", "copper": "Metals and Mining", "aluminium": "Metals and Mining",
        "precious_metals": "Metals and Mining", "natural_gas": "Oil and Gas"}


def load_exposures(which: str) -> list[Exposure]:
    path = ROOT / ("data/processed/eval/frozen_v1/exposures.json" if which == "frozen" else "data/processed/exposures.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return graph.with_derived([Exposure(**{k: e[k] for k in Exposure.__dataclass_fields__ if k in e}) for e in raw])


def returns(freq: str) -> pd.DataFrame:
    px = pd.read_parquet(ROOT / "data/processed/prices_adj.parquet")
    extra = pd.read_parquet(ROOT / "data/processed/factors_extra.parquet")
    df = px.join(extra[["GOLD", "EURINR", "NATGAS"]], how="outer").sort_index()
    if freq == "weekly":
        return np.log(df.ffill(limit=3).resample("W-FRI").last()).diff()
    # Daily: Indian trading days only (the stock is the outcome); a foreign price on an Indian holiday is carried.
    days = df[list(universe().index)].dropna(how="all").index
    return np.log(df.ffill(limit=3).reindex(days)).diff()


def tstat(y: pd.Series, mkt: pd.Series, f: pd.Series, lag: bool) -> float | None:
    """t statistic of the factor effect. Daily data adds yesterday's factor move (global prices settle after the Indian
    close) and tests the sum of today's and yesterday's coefficients."""
    cols = [y, mkt, f] + ([f.shift(1)] if lag else [])
    d = pd.concat(cols, axis=1).dropna()
    if len(d) < 40:
        return None
    X = np.column_stack([np.ones(len(d)), *(d.iloc[:, i] for i in range(1, d.shape[1]))])
    beta, *_ = np.linalg.lstsq(X, d.iloc[:, 0].to_numpy(), rcond=None)
    resid = d.iloc[:, 0].to_numpy() - X @ beta
    V = resid @ resid / (len(d) - X.shape[1]) * np.linalg.inv(X.T @ X)
    c = np.zeros(X.shape[1])
    c[2:] = 1.0
    return float(c @ beta / np.sqrt(c @ V @ c))


def perm_p(groups: list[tuple[np.ndarray, int]], rng: np.random.Generator, n: int = 10000) -> tuple[float, float]:
    """Observed gap in mean |t| (the first k values are the exposed companies), averaged over factors, and its one-sided
    permutation p-value, reshuffling which companies are exposed within each factor."""
    obs, null = 0.0, np.zeros(n)
    for a, k in groups:
        obs += a[:k].mean() - a[k:].mean()
        idx = np.argsort(rng.random((n, len(a))), axis=1)[:, :k]
        s = a[idx].sum(axis=1)
        null += s / k - (a.sum() - s) / (len(a) - k)
    obs, null = obs / len(groups), null / len(groups)
    return float(obs), float((1 + (null >= obs - 1e-12).sum()) / (1 + n))


def run(which: str, window: str, hidden_only: bool = False, freq: str = "daily") -> dict:
    a, b = WINDOWS[window]
    w = returns(freq).loc[a:b]
    u = universe()
    syms = list(u.index)
    exp = load_exposures(which)
    tables, tested = {}, []
    for factor, col in SERIES.items():
        exposed = sorted({e.symbol for e in exp if e.factor == factor} & set(syms))
        pool = [s for s in syms if not (hidden_only and u.loc[s, "sector"] == HOME.get(factor))]
        exposed = [s for s in exposed if s in pool]
        ts = {s: tstat(w[s], w["NIFTY500"], w[col], lag=freq == "daily") for s in pool}
        ts = {s: t for s, t in ts.items() if t is not None}
        ex = [abs(ts[s]) for s in exposed if s in ts]
        rest = [abs(t) for s, t in ts.items() if s not in exposed]
        row = {"series": col, "exposed": exposed, "mean_abs_t_exposed": round(float(np.mean(ex)), 3) if ex else None,
               "mean_abs_t_others": round(float(np.mean(rest)), 3) if rest else None,
               "t_by_company": {s: round(t, 2) for s, t in sorted(ts.items(), key=lambda kv: -abs(kv[1]))}}
        tables[factor] = row
        if len(ex) >= 2 and len(rest) >= 2:
            tested.append((factor, ts, set(exposed) & set(ts)))
    if not tested:
        return {"window": window, "store": which, "factors": tables, "test": None}

    rng = np.random.default_rng(7)
    arrays = {f: (np.array([abs(ts[s]) for s in sorted(e)] + [abs(v) for s, v in ts.items() if s not in e]), len(e))
              for f, ts, e in tested}
    observed, p = perm_p(list(arrays.values()), rng)
    for f, g in arrays.items():                  # the same test for one factor at a time
        tables[f]["gap"], tables[f]["permutation_p_one_sided"] = (round(x, 4) for x in perm_p([g], rng))
    return {"window": window, "store": which, "hidden_only": hidden_only, "frequency": freq, "periods": int(len(w)),
            "factors": tables,
            "test": {"factors_tested": [f for f, _, _ in tested], "mean_gap_in_abs_t": round(observed, 3),
                     "permutation_p_one_sided": round(p, 4),
                     "reading": "Positive gap = companies that disclose a factor move with it more than companies that do not."}}


def main() -> None:
    which = sys.argv[sys.argv.index("--store") + 1] if "--store" in sys.argv else "frozen"
    out = {w: run(which, w) for w in WINDOWS}
    out["after_reports_hidden_only"] = run(which, "after_reports", hidden_only=True)
    out["after_reports_weekly"] = run(which, "after_reports", freq="weekly")
    out["after_reports_hidden_only_weekly"] = run(which, "after_reports", hidden_only=True, freq="weekly")
    out["note"] = ("Primary result: after_reports (daily returns after the disclosures were published, with a one-day lag on "
                   "the factor). before_reports and the weekly versions are for comparison. Exposures come from the "
                   "extractor, not from the reference labels. Several factors are tested, so one factor's p below 0.05 "
                   "is weak evidence on its own.")
    name = "e4.json" if which == "frozen" else "e4_current_store.json"
    (ROOT / "data/processed/eval" / name).write_text(json.dumps(out, indent=1), encoding="utf-8")
    for w in [k for k in out if k != "note"]:
        r = out[w]
        print(w, r.get("periods"), {k: r["test"][k] for k in ("mean_gap_in_abs_t", "permutation_p_one_sided")} if r["test"] else None)
        for f, row in r["factors"].items():
            if "gap" in row:
                print(f"   {f:16} n={len(row['exposed']):2} gap {row['gap']:+.3f} p={row['permutation_p_one_sided']}")


if __name__ == "__main__":
    main()
