"""Run the risk engine on the stock-only sample portfolios with real prices. Hidden links need the annual reports."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from hiddenlink.data.prices import load, returns  # noqa: E402
from hiddenlink.engine import risk  # noqa: E402
from hiddenlink.engine.health import health_score  # noqa: E402
from hiddenlink.engine.portfolio import parse_csv, value_weights  # noqa: E402
from hiddenlink.engine.stress import SCENARIOS, replay  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

px = load()
close = load("close")
last = close[list(universe().symbol)].ffill().iloc[-1].to_dict()   # value holdings at raw, not adjusted, prices
for f in sorted((ROOT / "data/reference/portfolios").glob("*.csv")):
    w, unpriced = value_weights(parse_csv(f.read_text(encoding="utf-8")), last)
    r3 = returns([*w, "NIFTY50", "NIFTY500"]).iloc[-3 * 252:]
    p = risk.portfolio_returns(r3, w)
    c = risk.compare(p, r3["NIFTY500"])
    var, es = risk.var_es(p)
    bets = risk.diversification_ratio_sq(r3, w)
    score, parts = health_score(diversification=bets, largest_stock=max(w.values()), hhi=risk.hhi(w), max_hidden=None,
                                volatility=risk.annual_volatility(p), max_drawdown=risk.max_drawdown(p), max_fund_overlap=None)
    sec = {}
    for s, x in w.items():
        sec[universe().loc[s, "sector"]] = sec.get(universe().loc[s, "sector"], 0) + x
    top = max(sec, key=sec.get)
    print(f"\n{f.stem}: {len(w)} stocks, {len(sec)} sectors, top sector {top} {sec[top]:.0%}, unpriced {unpriced}")
    print(f"  effective holdings {risk.effective_holdings(w):.1f} | diversification ratio {bets:.2f} | health {score} (partial)")
    print(f"  vol {c['portfolio_vol']:.1%} vs Nifty500 {c['benchmark_vol']:.1%} | beta {c['beta']:.2f} | max fall {c['portfolio_max_drawdown']:.1%}"
          f" vs {c['benchmark_max_drawdown']:.1%} | VaR95 {var:.2%} ES {es:.2%} | days {c['days']}")
    print("  stress:", {k: f"{v['return']:.0%} ({v['covered']:.0%} covered)" for k in SCENARIOS if (v := replay(px, w, k))["return"] is not None})
