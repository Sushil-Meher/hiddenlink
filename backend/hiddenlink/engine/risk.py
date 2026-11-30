"""Risk measures. Inputs are simple daily returns. VaR and ES are reported as positive losses."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import TRADING_DAYS


def _norm(weights) -> np.ndarray:
    w = np.asarray(list(weights.values()) if isinstance(weights, dict) else weights, dtype=float)
    if w.size == 0 or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("weights must be non-negative, finite and not all zero")
    return w / w.sum()


def hhi(weights) -> float:
    w = _norm(weights)
    return float((w**2).sum())


def effective_holdings(weights) -> float:
    return 1.0 / hhi(weights)


def _cov(returns: pd.DataFrame, cols: list[str]) -> np.ndarray:
    return np.atleast_2d(np.cov(returns[cols].dropna().to_numpy(), rowvar=False))


def effective_bets(returns: pd.DataFrame, weights: dict[str, float]) -> float:
    """exp(entropy) of variance shares across principal components: how many independent bets there are."""
    w = _norm(weights)
    lam, vec = np.linalg.eigh(_cov(returns, list(weights)))
    contrib = (vec.T @ w) ** 2 * np.clip(lam, 0, None)
    if contrib.sum() <= 0:
        return float("nan")
    p = contrib / contrib.sum()
    p = p[p > 1e-15]
    return float(np.exp(-(p * np.log(p)).sum()))


def diversification_ratio_sq(returns: pd.DataFrame, weights: dict[str, float]) -> float:
    """(weighted average volatility / portfolio volatility)^2, Choueifaty. 1 means no diversification at all.

    Used in the health score instead of effective_bets: see docs/decisions/002.
    """
    w, cov = _norm(weights), _cov(returns, list(weights))
    return float((w @ np.sqrt(np.diag(cov))) ** 2 / (w @ cov @ w))


def portfolio_returns(returns: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Daily rebalanced to fixed weights. Pass returns from data.prices.returns, which has already handled missing dates."""
    r = returns[list(weights)].dropna()
    return pd.Series(r.to_numpy() @ _norm(weights), index=r.index, name="portfolio")


def annual_volatility(r: pd.Series) -> float:
    return float(r.std(ddof=1) * np.sqrt(TRADING_DAYS))


def ewma_volatility(r: pd.Series, lam: float = 0.94, seed: int = 30) -> float:
    """RiskMetrics one-step-ahead forecast, annualised. Seeded with the first `seed` squared returns."""
    x = r.to_numpy()
    if len(x) <= seed:
        raise ValueError("not enough data")
    var = float((x[:seed] ** 2).mean())
    for v in x[seed:]:
        var = lam * var + (1 - lam) * v * v
    return float(np.sqrt(var * TRADING_DAYS))


def drawdown_series(r: pd.Series) -> pd.Series:
    wealth = (1 + r).cumprod()
    return wealth / np.maximum(wealth.cummax(), 1.0) - 1   # the starting value counts as a peak


def max_drawdown(r: pd.Series) -> float:
    return float(min(drawdown_series(r).min(), 0.0))


def var_filtered(r: pd.Series, level: float = 0.95, lam: float = 0.94, seed: int = 30) -> float:
    """Filtered historical simulation: tomorrow's EWMA volatility times the historical quantile of standardised returns
    (each return divided by the volatility forecast made the day before it). It keeps the fat tails of the history and
    reacts to the current level of volatility. In the E6 backtest it was the only method with no rejection at 95% or 99%."""
    x = r.to_numpy()
    if len(x) <= 2 * seed:
        raise ValueError("not enough data")
    var = float((x[:seed] ** 2).mean())
    z = np.empty(len(x) - seed)
    for i, v in enumerate(x[seed:]):
        z[i] = v / np.sqrt(var)
        var = lam * var + (1 - lam) * v * v
    return float(-np.sqrt(var) * np.quantile(z, 1 - level))


def var_es(r: pd.Series, level: float = 0.95) -> tuple[float, float]:
    """Historical one-day VaR and expected shortfall."""
    q = float(np.quantile(r, 1 - level))
    return -q, float(-r[r <= q].mean())


def beta(r: pd.Series, bench: pd.Series) -> float:
    d = pd.concat([r, bench], axis=1, join="inner").dropna().to_numpy()
    return float(np.cov(d[:, 0], d[:, 1], ddof=1)[0, 1] / d[:, 1].var(ddof=1))


def tracking_error(r: pd.Series, bench: pd.Series) -> float:
    d = pd.concat([r, bench], axis=1, join="inner").dropna()
    return float((d.iloc[:, 0] - d.iloc[:, 1]).std(ddof=1) * np.sqrt(TRADING_DAYS))


def cagr(r: pd.Series) -> float:
    """Annualised by number of trading days, so the first return's holding day is counted."""
    return float((1 + r).prod() ** (TRADING_DAYS / len(r)) - 1)


def risk_contributions(returns: pd.DataFrame, weights: dict[str, float]) -> dict[str, float]:
    """Share of portfolio variance from each holding. Sums to 1; negative means it acts as a hedge."""
    cols, w = list(weights), _norm(weights)
    cov = _cov(returns, cols)
    return dict(zip(cols, (w * (cov @ w) / float(w @ cov @ w)).tolist(), strict=True))


def compare(r: pd.Series, bench: pd.Series) -> dict[str, float]:
    d = pd.concat([r.rename("p"), bench.rename("b")], axis=1, join="inner").dropna()
    p, b = d["p"], d["b"]
    return {"days": len(d), "portfolio_cagr": cagr(p), "benchmark_cagr": cagr(b),
            "portfolio_vol": annual_volatility(p), "benchmark_vol": annual_volatility(b),
            "beta": beta(p, b), "tracking_error": tracking_error(p, b), "correlation": float(p.corr(b)),
            "portfolio_max_drawdown": max_drawdown(p), "benchmark_max_drawdown": max_drawdown(b)}
