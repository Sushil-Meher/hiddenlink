"""Historical replay: what the current weights would have done in a past window, with no rebalancing."""
from __future__ import annotations

import pandas as pd

SCENARIOS = {
    "covid_crash_2020": ("2020-02-19", "2020-03-23", "COVID crash, Feb-Mar 2020"),
    "rate_shock_2022": ("2022-04-04", "2022-06-17", "Rate rises and war, Apr-Jun 2022"),
    "selloff_2024_25": ("2024-09-26", "2025-03-04", "Market fall, Sep 2024-Mar 2025"),
}


def replay(prices: pd.DataFrame, weights: dict[str, float], scenario: str) -> dict:
    start, end, label = SCENARIOS[scenario]
    px = prices.loc[start:end]
    have = [s for s in weights if s in px and len(px) >= 2 and px[s].iloc[[0, -1]].notna().all()]
    total, w = sum(weights.values()), sum(weights[s] for s in have)
    out = {"scenario": scenario, "label": label, "missing": sorted(set(weights) - set(have)),
           "covered": w / total if total else 0.0, "return": None, "by_holding": {}}
    if have:
        chg = {s: float(px[s].iloc[-1] / px[s].iloc[0] - 1) for s in have}
        out["by_holding"] = chg
        out["return"] = sum(weights[s] / w * chg[s] for s in have)
    return out
