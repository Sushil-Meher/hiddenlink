"""Which diversification measure separates portfolios we can rank by construction?

Candidates: (a) PCA entropy on raw returns (the plan), (b) PCA entropy on market-removed returns,
(c) squared diversification ratio (Choueifaty): (weighted average volatility / portfolio volatility)^2.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import numpy as np  # noqa: E402
from hiddenlink.data.prices import load, returns  # noqa: E402
from hiddenlink.engine import risk  # noqa: E402
from hiddenlink.engine.portfolio import parse_csv, value_weights  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

U = universe()
S = list(U.symbol)
R = returns([*S, "NIFTY50"]).dropna().iloc[-756:]
mkt = R["NIFTY50"]
resid = R[S].apply(lambda x: x - risk.beta(x, mkt) * mkt)


def dr2(r, w):
    cols, v = list(w), np.array(list(w.values()))
    v = v / v.sum()
    c = np.cov(r[cols].to_numpy(), rowvar=False)
    return float((v @ np.sqrt(np.diag(c)) / np.sqrt(v @ c @ v)) ** 2)


def three(w):
    return risk.effective_bets(R, w), risk.effective_bets(resid, w), dr2(R, w)


last = load("close")[S].ffill().iloc[-1].to_dict()
print(f"{'portfolio':24}{'raw PCA':>9}{'resid PCA':>11}{'DR^2':>7}")
for f in sorted((ROOT / "data/reference/portfolios").glob("*.csv")):
    w, _ = value_weights(parse_csv(f.read_text()), last)
    print(f"{f.stem:24}" + "".join(f"{x:9.2f}" for x in three(w)))
for name, syms in {"4 banks/finance": ["HDFCBANK", "ICICIBANK", "SBIN", "BAJFINANCE"], "2 IT": ["TCS", "INFY"],
                   "2 unrelated (TCS, NTPC)": ["TCS", "NTPC"], "all 30 equal": S}.items():
    print(f"{name:24}" + "".join(f"{x:9.2f}" for x in three(dict.fromkeys(syms, 1 / len(syms)))))

# Paired test by construction: 6 stocks from 6 sectors versus 6 stocks from at most 2 sectors.
rng = np.random.default_rng(0)
secs = U.sector.unique()
wins = np.zeros(3)
N = 1000
by = {k: list(U.index[U.sector == k]) for k in secs}
big = [k for k in secs if len(by[k]) >= 3]
for _ in range(N):
    a = [rng.choice(by[k]) for k in rng.choice(secs, 6, replace=False)]
    k1, k2 = rng.choice(big, 2, replace=False)
    b = [*rng.choice(by[k1], 3, replace=False), *rng.choice(by[k2], 3, replace=False)]
    wins += np.array(three(dict.fromkeys(a, 1 / 6))) > np.array(three(dict.fromkeys(b, 1 / 6)))
print("diversified ranked higher:", dict(zip(["raw PCA", "resid PCA", "DR^2"], (wins / N).round(3).tolist(), strict=True)))
