"""T1: hand-worked cases, independent cross-checks and properties."""
import math

import numpy as np
import pandas as pd
import pytest
from hiddenlink.engine import exposure as ex
from hiddenlink.engine import risk
from hiddenlink.engine.health import health_score
from hiddenlink.engine.portfolio import (
    CASH,
    UNKNOWN,
    Holding,
    PortfolioError,
    fund_overlap,
    look_through,
    parse_csv,
    value_weights,
)
from hiddenlink.engine.stress import replay
from hiddenlink.universe import isin_is_valid, universe
from hypothesis import given, settings
from hypothesis import strategies as st

weights_st = st.dictionaries(st.text("ABCDEFGH", min_size=1, max_size=3),
                             st.floats(0.001, 100), min_size=1, max_size=12)
books_st = weights_st.map(lambda d: {k: v / sum(d.values()) for k, v in d.items()})


def make_returns(n=600, k=4, seed=1):
    rng = np.random.default_rng(seed)
    common = rng.normal(0, 0.008, n)
    cols = {f"S{i}": 0.0003 + common * (0.5 + 0.2 * i) + rng.normal(0, 0.01, n) for i in range(k)}
    return pd.DataFrame(cols, index=pd.bdate_range("2022-01-03", periods=n))


# ---------- reference data ----------
@pytest.mark.parametrize("isin,ok", [("US0378331005", True), ("INE002A01018", True), ("INE002A01019", False),
                                     ("INE002A0101", False), ("ine002a01018", False), ("", False), (None, False),
                                     ("INE002A0101X", False)])
def test_isin(isin, ok):
    assert isin_is_valid(isin) is ok


def test_universe_has_thirty_valid_companies():
    u = universe()
    assert len(u) == 30
    assert u["sector"].nunique() >= 10


# ---------- CSV parsing ----------
def test_parse_merges_duplicates_at_weighted_cost():
    h = parse_csv("id,kind,quantity,cost\ntcs,stock,10,100\nTCS,stock,30,200\n")
    assert h == [Holding("TCS", "stock", 40.0, 175.0)]


def test_parse_accepts_bom_commas_and_case():
    h = parse_csv('﻿ID, Kind ,Quantity\nINFY,STOCK,"1,200"\n')
    assert h == [Holding("INFY", "stock", 1200.0, None)]


@pytest.mark.parametrize("text", [
    "", "id,kind\nTCS,stock\n", "id,kind,quantity\n", "id,kind,quantity\nTCS,bond,1\n",
    "id,kind,quantity\nTCS,stock,0\n", "id,kind,quantity\nTCS,stock,-5\n", "id,kind,quantity\nTCS,stock,abc\n",
    "id,kind,quantity\nTCS,stock,nan\n", "id,kind,quantity\nTCS,stock,inf\n", "id,kind,quantity\n,stock,1\n",
    "id,kind,quantity,cost\nTCS,stock,1,-2\n", "id,kind,quantity\nX,stock,1\nX,fund,1\n",
])
def test_parse_rejects_bad_files(text):
    with pytest.raises(PortfolioError):
        parse_csv(text)


def test_parse_row_limit():
    with pytest.raises(PortfolioError, match="Too many rows"):
        parse_csv("id,kind,quantity\n" + "\n".join(f"S{i},stock,1" for i in range(501)))


# ---------- weights and look-through ----------
def test_value_weights_hand_case_and_unpriced():
    h = [Holding("A", "stock", 10), Holding("B", "stock", 5), Holding("C", "stock", 1), Holding("CASH", "cash", 100)]
    w, missing = value_weights(h, {"A": 20, "B": 20})
    assert w == {"A": 0.5, "B": 0.25, "CASH": 0.25} and missing == ["C"]


def test_look_through_hand_case():
    # 40% direct A; 60% fund F holding A 10%, B 50%, cash 5%, 35% not identified
    lt = look_through({"A": 0.4, "F": 0.6}, {"A": "stock", "F": "fund"}, {"F": {"A": 0.10, "B": 0.50, CASH: 0.05}})
    assert lt.weights == pytest.approx({"A": 0.46, "B": 0.30})
    assert lt.cash == pytest.approx(0.03) and lt.unknown == pytest.approx(0.21)
    assert lt.direct == {"A": 0.4} and lt.via_fund["A"]["F"] == pytest.approx(0.06)


def test_look_through_unknown_fund_is_unknown_not_dropped():
    lt = look_through({"F": 1.0}, {"F": "fund"}, {})
    assert lt.unknown == 1.0 and lt.weights == {}


def test_look_through_rejects_bad_fund():
    for book in ({"A": 0.9, "B": 0.3}, {"A": -0.1, "B": 0.5}):
        with pytest.raises(PortfolioError):
            look_through({"F": 1.0}, {"F": "fund"}, {"F": book})


@given(books_st, books_st, st.floats(0, 1))
def test_look_through_conserves_weight(a, b, share):
    lt = look_through({"F": share, "G": 1 - share}, {"F": "fund", "G": "fund"}, {"F": a, "G": b})
    assert sum(lt.weights.values()) + lt.cash + lt.unknown == pytest.approx(1.0)


def test_overlap_hand_case():
    a, b = {"A": 0.5, "B": 0.3, CASH: 0.2}, {"A": 0.2, "B": 0.4, UNKNOWN: 0.2, CASH: 0.2}
    assert fund_overlap(a, b) == pytest.approx(0.5)


@given(books_st, books_st)
def test_overlap_properties(a, b):
    assert fund_overlap(a, b) == pytest.approx(fund_overlap(b, a))
    assert -1e-12 <= fund_overlap(a, b) <= 1 + 1e-9
    assert fund_overlap(a, a) == pytest.approx(1.0)


# ---------- risk ----------
def test_hhi_hand_cases():
    assert risk.hhi([0.5, 0.3, 0.2]) == pytest.approx(0.38)
    assert risk.effective_holdings([1, 1, 1, 1]) == pytest.approx(4)
    assert risk.hhi({"only": 7}) == 1.0


@given(weights_st, st.floats(0.01, 1000))
def test_hhi_properties(w, k):
    v = risk.hhi(w)
    assert 1 / len(w) - 1e-9 <= v <= 1 + 1e-9
    assert risk.hhi({s: x * k for s, x in w.items()}) == pytest.approx(v)


@pytest.mark.parametrize("bad", [[], [0, 0], [1, -1], [float("nan")]])
def test_bad_weights_rejected(bad):
    with pytest.raises(ValueError):
        risk.hhi(bad)


def test_drawdown_hand_case_counts_starting_value():
    r = pd.Series([0.10, -0.50, 0.20])       # 1.10, 0.55, 0.66
    assert risk.max_drawdown(r) == pytest.approx(-0.5)
    assert risk.max_drawdown(pd.Series([-0.2, 0.1])) == pytest.approx(-0.2)
    assert risk.max_drawdown(pd.Series([0.1, 0.1])) == 0.0


@given(st.lists(st.floats(-0.2, 0.2), min_size=2, max_size=60))
def test_drawdown_bounds(xs):
    assert -1 <= risk.max_drawdown(pd.Series(xs)) <= 0


def test_beta_of_scaled_benchmark():
    b = make_returns()["S0"]
    assert risk.beta(1.5 * b, b) == pytest.approx(1.5)
    assert risk.tracking_error(b, b) == 0


def test_var_es_hand_case():
    r = pd.Series(np.arange(-50, 51) / 1000)  # 101 points: 5th percentile is exactly the 6th smallest, -0.045
    v, es = risk.var_es(r, 0.95)
    assert v == pytest.approx(0.045)
    assert es == pytest.approx(np.mean([0.050, 0.049, 0.048, 0.047, 0.046, 0.045]))
    assert es >= v


def test_cagr_hand_case():
    assert risk.cagr(pd.Series([0.0] * 251 + [0.12])) == pytest.approx(0.12)


def test_ewma_hand_case():
    r = pd.Series([0.01] * 30 + [0.02])
    assert risk.ewma_volatility(r) == pytest.approx(math.sqrt((0.94 * 1e-4 + 0.06 * 4e-4) * 252))
    with pytest.raises(ValueError):
        risk.ewma_volatility(r.iloc[:30])


def test_effective_bets_limits():
    rng = np.random.default_rng(0)
    ind = pd.DataFrame(rng.normal(0, 0.01, (200_000, 4)), columns=list("ABCD"))
    w = dict.fromkeys("ABCD", 0.25)
    # Independent assets with equal variance: eigenvectors are arbitrary, so use distinct variances for a fixed answer
    ind *= [1.0, 1.3, 1.6, 1.9]
    p = np.array([1.0, 1.3, 1.6, 1.9]) ** 2
    p /= p.sum()
    assert risk.effective_bets(ind, w) == pytest.approx(math.exp(-(p * np.log(p)).sum()), rel=0.03)
    same = pd.DataFrame({c: ind["A"] for c in "ABCD"})
    assert risk.effective_bets(same, w) == pytest.approx(1.0, abs=1e-3)


def test_diversification_ratio_hand_cases():
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.01, 400_000)
    same = pd.DataFrame({"A": x, "B": 2 * x})
    assert risk.diversification_ratio_sq(same, {"A": 0.5, "B": 0.5}) == pytest.approx(1)
    ind = pd.DataFrame(rng.normal(0, 0.01, (400_000, 4)), columns=list("ABCD"))
    assert risk.diversification_ratio_sq(ind, dict.fromkeys("ABCD", 1)) == pytest.approx(4, rel=0.02)
    assert risk.diversification_ratio_sq(ind, {"A": 1}) == pytest.approx(1)


def test_risk_contributions_sum_to_one():
    c = risk.risk_contributions(make_returns(), {"S0": 0.1, "S1": 0.2, "S2": 0.3, "S3": 0.4})
    assert sum(c.values()) == pytest.approx(1)


def test_portfolio_returns_hand_case_ignores_incomplete_days():
    r = pd.DataFrame({"A": [0.1, 0.2, np.nan], "B": [0.3, 0.0, 0.5]}, index=pd.bdate_range("2024-01-01", periods=3))
    assert risk.portfolio_returns(r, {"A": 1, "B": 3}).tolist() == pytest.approx([0.25, 0.05])


def test_cross_check_with_quantstats():
    qs = pytest.importorskip("quantstats")
    df = make_returns(seed=7)
    r, b = df["S1"], df["S0"]
    assert risk.annual_volatility(r) == pytest.approx(qs.stats.volatility(r, periods=252), rel=1e-6)
    assert risk.max_drawdown(r) == pytest.approx(qs.stats.max_drawdown(r), rel=1e-6)
    assert risk.beta(r, b) == pytest.approx(np.polyfit(b, r, 1)[0], rel=1e-9)


@settings(max_examples=30, deadline=None)
@given(st.floats(0.1, 1000))
def test_portfolio_risk_unchanged_by_scaling_weights(k):
    df = make_returns()
    w = {"S0": 0.2, "S1": 0.8}
    a, b = risk.portfolio_returns(df, w), risk.portfolio_returns(df, {s: x * k for s, x in w.items()})
    assert risk.annual_volatility(a) == pytest.approx(risk.annual_volatility(b))


# ---------- hidden links ----------
SEC = {"PAINT": "Paint", "TYRE": "Tyre", "AIR": "Airline", "P2": "Paint"}
CRUDE = [ex.Exposure(s, "commodity", "crude", -1, None, None, f"e-{s}") for s in ("PAINT", "TYRE", "AIR")]


def test_hidden_link_worked_example_from_plan():
    h = ex.hidden_link("crude", CRUDE, {"PAINT": 0.14, "TYRE": 0.10, "AIR": 0.10}, SEC)
    assert h.breadth == pytest.approx(0.34)
    assert h.hidden == pytest.approx(0.20)
    assert h.net is None and h.net_coverage == 0      # nothing disclosed, so no net figure is invented
    assert h.evidence_ids == ("e-PAINT", "e-TYRE", "e-AIR")


def test_hidden_link_is_exactly_zero_in_one_sector():
    e = [ex.Exposure("PAINT", "commodity", "tio2"), ex.Exposure("P2", "commodity", "tio2")]
    assert ex.hidden_link("tio2", e, {"PAINT": 0.1, "P2": 0.2}, SEC).hidden == 0.0


def test_holding_with_two_disclosures_counts_once():
    h = ex.hidden_link("crude", CRUDE + [ex.Exposure("PAINT", "commodity", "crude")], {"PAINT": 0.14, "AIR": 0.1}, SEC)
    assert h.breadth == pytest.approx(0.24)


def test_net_exposure_uses_hedge_and_only_disclosed_rows():
    e = [ex.Exposure("PAINT", "commodity", "crude", -1, 0.5, 0.2), ex.Exposure("AIR", "commodity", "crude", -1, 0.4, None)]
    h = ex.hidden_link("crude", e, {"PAINT": 0.2, "AIR": 0.2}, SEC)
    assert h.net == pytest.approx(0.2 * -1 * 0.5 * 0.8)
    assert h.net_coverage == pytest.approx(0.5)


def test_opposite_directions_offset():
    e = [ex.Exposure("PAINT", "commodity", "crude", -1, 1, 0), ex.Exposure("AIR", "commodity", "crude", +1, 1, 0)]
    assert ex.hidden_link("crude", e, {"PAINT": 0.2, "AIR": 0.2}, SEC).net == pytest.approx(0)


def test_links_need_two_holdings_and_are_sorted():
    e = CRUDE + [ex.Exposure("AIR", "currency", "usd")]
    out = ex.all_hidden_links(e, {"PAINT": 0.1, "TYRE": 0.1, "AIR": 0.1}, SEC)
    assert [h.factor for h in out] == ["crude"]


def test_commonness_is_share_of_companies_read():
    e = CRUDE + [ex.Exposure(s, "interest_rate", "rates") for s in ("PAINT", "TYRE", "AIR", "P2")]
    assert ex.commonness(e) == {"crude": pytest.approx(3 / 4), "rates": 1.0}
    assert ex.commonness(e, companies=10) == {"crude": pytest.approx(0.3), "rates": pytest.approx(0.4)}
    assert ex.commonness([]) == {}


def test_rare_shared_risk_outranks_one_everybody_reports():
    # Rates touch more of the portfolio across more sectors, but every company read reports them; crude is rarer.
    others = [ex.Exposure(f"X{i}", "interest_rate", "rates") for i in range(26)]
    e = CRUDE + others + [ex.Exposure(s, "interest_rate", "rates") for s in ("PAINT", "TYRE", "AIR", "BANK")]
    w = {"PAINT": 0.25, "TYRE": 0.25, "AIR": 0.25, "BANK": 0.25}
    out = ex.all_hidden_links(e, w, {**SEC, "BANK": "Bank"}, companies=30)
    rates, crude = (next(h for h in out if h.factor == f) for f in ("rates", "crude"))
    assert rates.hidden > crude.hidden                      # unweighted, rates would lead
    assert rates.common == 1.0 and rates.score == 0.0
    assert crude.common == pytest.approx(0.1) and crude.score == pytest.approx(crude.hidden * 0.9)
    assert [h.factor for h in out] == ["crude", "rates"]


def test_score_equals_hidden_when_commonness_is_not_given():
    h = ex.hidden_link("crude", CRUDE, {"PAINT": 0.14, "TYRE": 0.10, "AIR": 0.10}, SEC)
    assert h.common == 0.0 and h.score == h.hidden


@given(weights_st)
def test_hidden_never_exceeds_breadth(w):
    total = sum(w.values())
    w = {k: v / total for k, v in w.items()}
    e = [ex.Exposure(s, "commodity", "f") for s in w]
    h = ex.hidden_link("f", e, w, {s: s[0] for s in w})
    assert -1e-12 <= h.hidden <= h.breadth + 1e-12
    out = ex.all_hidden_links(e + [ex.Exposure("ZZ", "commodity", "g")], w, {s: s[0] for s in w})
    assert all(-1e-12 <= x.score <= x.hidden + 1e-12 and 0 < x.common <= 1 for x in out)


def test_coverage_counts_unknown_in_denominator():
    assert ex.graph_coverage({"A": 0.3, "B": 0.2}, {"A"}, unknown=0.5) == pytest.approx(0.3)
    assert ex.graph_coverage({}, set()) == 0


# ---------- health and stress ----------
BEST = dict(diversification=3.5, largest_stock=0.05, hhi=0.04, max_hidden=0.0, volatility=0.10, max_drawdown=-0.1,
            max_fund_overlap=0.1)


def test_health_extremes_and_weights():
    assert health_score(**BEST)[0] == 100
    worst = dict(diversification=1, largest_stock=0.9, hhi=0.8, max_hidden=0.5, volatility=0.6, max_drawdown=-0.7,
                 max_fund_overlap=0.9)
    score, parts = health_score(**worst)
    assert score == 0 and sum(p.out_of for p in parts) == 100 and all(p.reason for p in parts)


def test_missing_part_is_rescaled_and_earns_nothing():
    score, parts = health_score(**{**BEST, "max_hidden": None, "largest_stock": 0.9, "hhi": 0.8})
    assert score == pytest.approx(100 * (25 + 20 + 10) / 75, abs=0.1)
    assert next(p for p in parts if p.name == "hidden_links").points is None


@given(st.floats(0, 1), st.floats(0, 1))
def test_more_hidden_risk_never_raises_score(x, y):
    lo, hi = sorted((x, y))
    assert health_score(**{**BEST, "max_hidden": hi})[0] <= health_score(**{**BEST, "max_hidden": lo})[0]


def test_stress_replay_hand_case_and_missing():
    idx = pd.to_datetime(["2020-02-19", "2020-03-02", "2020-03-23"])
    px = pd.DataFrame({"A": [100, 90, 50], "B": [100, 100, 80], "C": [np.nan, 10, 5]}, index=idx)
    out = replay(px, {"A": 0.5, "B": 0.25, "C": 0.25}, "covid_crash_2020")
    assert out["return"] == pytest.approx((0.5 * -0.5 + 0.25 * -0.2) / 0.75)
    assert out["missing"] == ["C"] and out["covered"] == pytest.approx(0.75)



def test_filtered_var_matches_normal_quantile_on_steady_returns():
    r = pd.Series(np.random.default_rng(3).normal(0, 0.01, 3000))
    today = risk.ewma_volatility(r) / math.sqrt(252)        # the EWMA level itself is noisy; the multiple of it is not
    assert risk.var_filtered(r, 0.95) / today == pytest.approx(1.645, rel=0.06)
    assert risk.var_filtered(r, 0.99) > risk.var_filtered(r, 0.95)


def test_filtered_var_reacts_to_a_calm_history_turning_rough():
    rng = np.random.default_rng(4)
    r = pd.Series(np.r_[rng.normal(0, 0.005, 700), rng.normal(0, 0.03, 40)])
    hist, _ = risk.var_es(r, 0.95)
    assert risk.var_filtered(r, 0.95) > 2 * hist
