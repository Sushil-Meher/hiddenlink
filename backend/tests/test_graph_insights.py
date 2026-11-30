import pytest
from hiddenlink.engine import graph, insights
from hiddenlink.engine.exposure import Exposure, all_hidden_links

E = [Exposure("INDIGO", "commodity", "aviation_turbine_fuel", -1, 0.4, 0.5, "ev1"),
     Exposure("ASIANPAINT", "commodity", "monomers", -1, 0.2, 0.0, "ev2"),
     Exposure("ONGC", "commodity", "crude_oil", 1, 0.9, 0.0, "ev3"),
     Exposure("TCS", "currency", "usd", 1, 0.5, 0.6, "ev4")]
SEC = {"INDIGO": "Services", "ASIANPAINT": "Consumer Durables", "ONGC": "Oil and Gas", "TCS": "Information Technology"}
W = {"INDIGO": 0.2, "ASIANPAINT": 0.2, "ONGC": 0.1, "TCS": 0.5}


def test_parent_is_added_once_without_amounts():
    d = graph.with_derived(E + [Exposure("ASIANPAINT", "commodity", "polymers", -1, 0.1, 0.0, "ev5")])
    crude = [e for e in d if e.factor == "crude_oil"]
    assert sorted(e.symbol for e in crude) == ["ASIANPAINT", "INDIGO", "ONGC"]
    ind = next(e for e in crude if e.symbol == "INDIGO")
    assert (ind.direction, ind.materiality, ind.hedged) == (None, None, None) and ind.evidence_id == "ev1"


def test_derived_links_never_create_net_exposure():
    link = next(h for h in all_hidden_links(graph.with_derived(E), W, SEC) if h.factor == "crude_oil")
    assert link.breadth == pytest.approx(0.5)
    assert link.net == pytest.approx(0.1 * 1 * 0.9)            # only ONGC disclosed crude itself
    assert link.net_coverage == pytest.approx(0.1 / 0.5)


def test_trace_marks_the_rule_step_and_keeps_evidence():
    g = graph.build(E)
    assert graph.trace(g, "INDIGO", "crude_oil") == [
        {"from": "INDIGO", "to": "aviation_turbine_fuel", "derived": False, "evidence": ["ev1"]},
        {"from": "aviation_turbine_fuel", "to": "crude_oil", "derived": True, "evidence": []}]
    assert graph.trace(g, "TCS", "crude_oil") == [] and graph.trace(g, "NOPE", "usd") == []


def test_shared_factors():
    g = graph.build(E)
    assert graph.shared(g, ["INDIGO", "ASIANPAINT", "TCS", "ONGC"]) == {"crude_oil": ["ASIANPAINT", "INDIGO", "ONGC"]}


def test_two_disclosures_on_one_edge_keep_both_evidence():
    g = graph.build(E + [Exposure("TCS", "currency", "usd", 1, None, None, "ev9")])
    assert g["TCS"]["usd"]["evidence"] == ["ev4", "ev9"]


def make(**kw):
    base = dict(weights={"A": 0.1}, names={}, sectors={}, groups={}, links=[], overlaps=[], coverage=1.0, unknown=0.0,  # noqa: C408
                unpriced=[], via_fund={}, direct={}, comparison=None)
    return insights.build(**{**base, **kw})


def test_no_insight_when_nothing_is_wrong():
    assert make() == []


@pytest.mark.parametrize("kw,id_,sev", [
    ({"weights": {"A": 0.16}}, "stock:A", "medium"), ({"weights": {"A": 0.30}}, "stock:A", "high"),
    ({"sectors": {"IT": 0.36}}, "sector:IT", "medium"), ({"groups": {"Tata": 0.40}}, "business group:Tata", "high"),
    ({"overlaps": [("F", "G", 0.6)]}, "overlap:F:G", "medium"), ({"unpriced": ["X"]}, "unpriced", "high"),
    ({"coverage": 0.4, "unknown": 0.1}, "coverage", "info"),
    ({"weights": {"A": 0.1}, "direct": {"A": 0.06}, "via_fund": {"A": {"F": 0.04}}}, "double:A", "medium"),
    ({"comparison": {"portfolio_max_drawdown": -0.30, "benchmark_max_drawdown": -0.20, "days": 700}}, "drawdown", "medium"),
])
def test_each_rule_fires(kw, id_, sev):
    out = make(**kw)
    assert [(i.id, i.severity) for i in out] == [(id_, sev)]


@pytest.mark.parametrize("kw", [{"weights": {"A": 0.15}}, {"sectors": {"IT": 0.35}}, {"overlaps": [("F", "G", 0.5)]},
                                {"direct": {"A": 0.1}}, {"via_fund": {"A": {"F": 0.04}}},
                                {"comparison": {"portfolio_max_drawdown": -0.24, "benchmark_max_drawdown": -0.20, "days": 9}}])
def test_rules_do_not_fire_at_or_below_the_limit(kw):
    assert make(**kw) == []


def test_link_insight_has_evidence_and_no_advice_words():
    links = all_hidden_links(graph.with_derived(E), W, SEC)
    out = make(weights=W, links=links, sectors={"X": 0.6}, unpriced=["Q"], coverage=0.5)
    link = next(i for i in out if i.id == "link:crude_oil")
    assert set(link.evidence_ids) == {"ev1", "ev2", "ev3"} and "not a forecast" in link.detail
    text = " ".join(f"{i.title} {i.detail}" for i in out).lower()
    assert not any(f" {w} " in f" {text} " for w in ("buy", "sell", "should", "recommend", "reduce", "avoid"))
    assert [i.severity for i in out] == sorted((i.severity for i in out), key=["high", "medium", "info"].index)
