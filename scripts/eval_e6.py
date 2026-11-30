"""E6: is the one-day value at risk right as often as it claims? Walk forward day by day, forecast tomorrow's VaR with
only past data, then count the days the loss was worse. A correct 95% VaR is broken on about 5% of days (99%: 1%), and
the breaks should not bunch together.

  python scripts/eval_e6.py

Methods: the app's own (historical, 3 years), historical 1 year, EWMA normal (RiskMetrics, lambda 0.94),
GARCH(1,1) with Student-t errors (refitted monthly), and filtered historical simulation (EWMA volatility times the
historical distribution of standardised returns). Tests: Kupiec (right number of breaks), Christoffersen (breaks
independent), and for the volatility forecasts behind them the QLIKE loss (lower is better) with a Diebold-Mariano test.
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink import service  # noqa: E402
from hiddenlink.data import prices  # noqa: E402
from hiddenlink.engine import risk  # noqa: E402
from hiddenlink.engine.portfolio import parse_csv  # noqa: E402

START = "2023-01-01"
LEVELS = (0.05, 0.01)
REFIT = 21
warnings.filterwarnings("ignore")


def named_portfolios() -> dict[str, dict[str, float]]:
    out = {}
    for f in sorted((ROOT / "data/reference/portfolios").glob("*.csv")):
        w = service.analyse(parse_csv(f.read_text(encoding="utf-8"))).lt.weights
        out[f"sample:{f.stem}"] = {s: v for s, v in w.items() if s in service.universe().index}
    for split in ("test", "dev"):
        for q in json.loads((ROOT / f"data/reference/questions/{split}.json").read_text(encoding="utf-8")):
            name = f"{split}:{q['portfolio']}"
            if name not in out:
                out[name] = dict(service.analyse(parse_csv(q["csv"])).lt.weights)
    return out


def kupiec(x: int, n: int, p: float) -> float:
    if x in (0, n):
        lr = -2 * (n * np.log(1 - p) if x == 0 else n * np.log(p))
    else:
        ph = x / n
        lr = -2 * ((n - x) * np.log(1 - p) + x * np.log(p) - (n - x) * np.log(1 - ph) - x * np.log(ph))
    return float(1 - chi2.cdf(lr, 1))


def christoffersen(hits: np.ndarray) -> float:
    a, b = hits[:-1], hits[1:]
    n00, n01 = int(((a == 0) & (b == 0)).sum()), int(((a == 0) & (b == 1)).sum())
    n10, n11 = int(((a == 1) & (b == 0)).sum()), int(((a == 1) & (b == 1)).sum())
    p01 = n01 / max(n00 + n01, 1)
    p11 = n11 / max(n10 + n11, 1)
    p1 = (n01 + n11) / max(n00 + n01 + n10 + n11, 1)

    def ll(p, k0, k1):
        return (k0 * np.log(1 - p) if k0 and p < 1 else 0.0) + (k1 * np.log(p) if k1 and p > 0 else 0.0)
    lr = -2 * (ll(p1, n00 + n10, n01 + n11) - ll(p01, n00, n01) - ll(p11, n10, n11))
    return float(1 - chi2.cdf(max(lr, 0.0), 1))


def diebold_mariano(l1: np.ndarray, l2: np.ndarray, lags: int = 5) -> tuple[float, float]:
    """Mean loss difference (l1 - l2) and its two-sided p-value, with a Newey-West variance."""
    d = l1 - l2
    n, m = len(d), d.mean()
    e = d - m
    v = e @ e / n + 2 * sum((1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n for k in range(1, lags + 1))
    stat = m / np.sqrt(v / n)
    return float(m), float(2 * (1 - norm.cdf(abs(stat))))


def garch_forecasts(r: pd.Series, test_index: pd.Index) -> tuple[pd.Series, dict[float, pd.Series]]:
    """One-day-ahead sigma and the Student-t quantiles, refitted every REFIT days on the past 3 years."""
    from arch import arch_model
    sig = pd.Series(index=test_index, dtype=float)
    q = {p: pd.Series(index=test_index, dtype=float) for p in LEVELS}
    pos = {d: i for i, d in enumerate(r.index)}
    for k in range(0, len(test_index), REFIT):
        chunk = test_index[k:k + REFIT]
        i0 = pos[chunk[0]]
        hist = r.iloc[max(0, i0 - service.WINDOW):i0] * 100
        fit = arch_model(hist, vol="GARCH", p=1, q=1, dist="t", mean="Constant").fit(disp="off")
        tq = {p: float(fit.model.distribution.ppf(p, [fit.params["nu"]])) for p in LEVELS}
        # filter forward through the chunk with fixed parameters: each day uses returns up to the day before only
        om, al, be, mu = fit.params["omega"], fit.params["alpha[1]"], fit.params["beta[1]"], fit.params["mu"]
        s2 = float(fit.conditional_volatility.iloc[-1] ** 2)
        e_prev = float(hist.iloc[-1] - mu)
        for d in chunk:
            s2 = om + al * e_prev ** 2 + be * s2
            sig[d] = np.sqrt(s2) / 100
            for p in LEVELS:
                q[p][d] = (mu + np.sqrt(s2) * tq[p]) / 100
            e_prev = float(r.loc[d] * 100 - mu)
    return sig, q


def backtest(r: pd.Series) -> dict:
    test = r.loc[START:].index
    ew = r.pow(2).ewm(alpha=1 - 0.94, adjust=False).mean().shift(1)
    gs, gq = garch_forecasts(r, test)
    out = {}
    for p in LEVELS:
        var = {"app_historical_3y": -r.rolling(service.WINDOW).quantile(p).shift(1),
               "historical_1y": -r.rolling(252).quantile(p).shift(1),
               "ewma_normal": -(norm.ppf(p) * np.sqrt(ew)),
               "garch_t": -gq[p],
               # filtered historical simulation: today's EWMA volatility times the past 3 years of standardised returns
               "filtered_historical": -(np.sqrt(ew) * (r / np.sqrt(ew)).rolling(service.WINDOW).quantile(p).shift(1))}
        level = {}
        for m, v in var.items():
            v = v.reindex(test)
            hits = (r.reindex(test) < -v).astype(int).to_numpy()
            level[m] = {"days": int(len(hits)), "breaks": int(hits.sum()), "rate": round(float(hits.mean()), 4),
                        "kupiec_p": round(kupiec(int(hits.sum()), len(hits), p), 4),
                        "christoffersen_p": round(christoffersen(hits), 4)}
        out[f"var{int(round(100 * (1 - p)))}"] = level
    sig2 = {"historical_3y_variance": r.rolling(service.WINDOW).var().shift(1), "ewma": ew, "garch_t": gs ** 2}
    y2 = r.reindex(test).to_numpy() ** 2
    loss = {m: np.log(s.reindex(test).to_numpy()) + y2 / s.reindex(test).to_numpy() for m, s in sig2.items()}
    out["qlike"] = {m: round(float(v.mean()), 4) for m, v in loss.items()}
    out["dm_ewma_vs"] = {m: dict(zip(("mean_loss_gap", "p"), (round(x, 4) for x in diebold_mariano(loss["ewma"], loss[m])),
                                     strict=True)) for m in ("historical_3y_variance", "garch_t")}
    return out


def main() -> None:
    R = prices.returns(list(service.universe().index))   # stocks only: history from 2019 (the index files start in 2023)
    res = {}
    for name, w in named_portfolios().items():
        res[name] = backtest(risk.portfolio_returns(R, w))
        print(name, {m: (v["breaks"], v["rate"], v["kupiec_p"]) for m, v in res[name]["var95"].items()})
    summary = {}
    for lv in ("var95", "var99"):
        summary[lv] = {m: {"mean_break_rate": round(float(np.mean([r[lv][m]["rate"] for r in res.values()])), 4),
                           "kupiec_rejected_at_5pct": sum(r[lv][m]["kupiec_p"] < 0.05 for r in res.values()),
                           "christoffersen_rejected_at_5pct": sum(r[lv][m]["christoffersen_p"] < 0.05 for r in res.values()),
                           "portfolios": len(res)} for m in next(iter(res.values()))[lv]}
    q = {m: round(float(np.mean([r["qlike"][m] for r in res.values()])), 4) for m in next(iter(res.values()))["qlike"]}
    wins = {m: sum(min(r["qlike"], key=r["qlike"].get) == m for r in res.values()) for m in q}
    dm = {m: {"ewma_significantly_better": sum(r["dm_ewma_vs"][m]["mean_loss_gap"] < 0 and r["dm_ewma_vs"][m]["p"] < 0.05
                                               for r in res.values()),
              "ewma_significantly_worse": sum(r["dm_ewma_vs"][m]["mean_loss_gap"] > 0 and r["dm_ewma_vs"][m]["p"] < 0.05
                                              for r in res.values())} for m in ("historical_3y_variance", "garch_t")}
    out = {"from": START, "target_break_rates": {"var95": 0.05, "var99": 0.01}, "summary": summary, "qlike_mean": q,
           "qlike_best_count": wins, "diebold_mariano_ewma_vs": dm, "portfolios": res,
           "note": "Each day's VaR uses only returns up to the day before. Portfolios: the four sample portfolios and every "
                   "portfolio in the evaluation questions."}
    (ROOT / "data/processed/eval/e6.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("summary", "qlike_mean", "qlike_best_count", "diebold_mariano_ewma_vs")}, indent=1))


if __name__ == "__main__":
    main()
