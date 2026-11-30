"""T2: the data checks must catch planted faults."""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from hiddenlink.data import prices
from hiddenlink.data.prices import quality
from hiddenlink.engine import risk
from hiddenlink.universe import universe

TODAY = date(2026, 11, 26)


@pytest.fixture
def frames():
    idx = pd.bdate_range(end="2026-11-25", periods=800)
    rng = np.random.default_rng(3)
    syms = list(universe()["symbol"])
    px = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (800, 30)), axis=0)), index=idx, columns=syms)
    return {"adj": px, "splits": pd.DataFrame(0.0, index=idx, columns=syms)}


def test_clean_data_passes(frames):
    q = quality(frames, TODAY)
    assert q["blocking"] == [] and q["review"] == []


def test_unadjusted_split_blocks(frames):
    d = frames["adj"].index[400]
    frames["adj"].loc[d:, "TCS"] /= 2
    frames["splits"].loc[d, "TCS"] = 2.0
    assert any(b.startswith("TCS") for b in quality(frames, TODAY)["blocking"])


def test_real_crash_is_reviewed_not_blocked(frames):
    frames["adj"].loc[frames["adj"].index[400]:, "TCS"] *= 0.7
    q = quality(frames, TODAY)
    assert q["blocking"] == [] and any(r.startswith("TCS") for r in q["review"])


def test_stale_old_negative_future_and_duplicate_are_caught(frames):
    a = frames["adj"]
    a.iloc[100:110, a.columns.get_loc("INFY")] = a.iloc[100, a.columns.get_loc("INFY")]
    a.iloc[-30:, a.columns.get_loc("ITC")] = np.nan
    a.iloc[50, a.columns.get_loc("LT")] = -1
    q = quality(frames, TODAY)
    assert any("INFY: price unchanged" in r for r in q["review"])
    assert any("ITC: last price" in b for b in q["blocking"])
    assert "LT: non-positive price" in q["blocking"]
    assert "future dates" in quality(frames, date(2026, 11, 1))["blocking"]
    dup = {"adj": pd.concat([a, a.iloc[[-1]]]), "splits": frames["splits"]}
    assert "duplicate dates" in quality(dup, TODAY)["blocking"]


def test_missing_index_day_does_not_change_the_portfolio_path(monkeypatch):
    idx = pd.bdate_range("2026-01-01", periods=6)
    px = pd.DataFrame({"TCS": [100, 120, 90, 60, 80, 100.0], "NIFTY500": [10, 11, np.nan, 9, 10, 11.0]}, index=idx)
    monkeypatch.setattr(prices, "load", lambda name="adj": px)
    alone, both = prices.returns(["TCS"]), prices.returns(["TCS", "NIFTY500"])
    assert (1 + alone["TCS"]).prod() == pytest.approx(1.0) == (1 + both["TCS"]).prod()     # nothing lost over the gap
    assert risk.max_drawdown(both["TCS"]) == pytest.approx(-0.5)                              # 120 to 60, as in the full path
    c = risk.compare(both["TCS"], both["NIFTY500"])
    assert c["portfolio_max_drawdown"] == pytest.approx(risk.max_drawdown(both["TCS"])) and c["days"] == len(both)
