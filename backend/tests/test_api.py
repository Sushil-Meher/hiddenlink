"""T4 and T5: API contract, isolation and abuse tests. Uses generated prices, so it runs without any downloaded data."""
import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from hiddenlink import llm, service, store
from hiddenlink.agent import agent
from hiddenlink.api.app import MAX_UPLOAD, create_app
from hiddenlink.config import PROCESSED
from hiddenlink.data import prices
from hiddenlink.engine.exposure import Exposure
from hiddenlink.store import Evidence
from hiddenlink.universe import universe

K = {"X-API-Key": "demo-key"}
CSV = "id,kind,quantity\nTCS,stock,10\nINDIGO,stock,10\nASIANPAINT,stock,10\nF1,fund,5\nF2,fund,5\n"


@pytest.fixture
def client(monkeypatch):
    idx = pd.bdate_range("2019-06-03", periods=1900)
    rng = np.random.default_rng(5)
    cols = [*universe()["symbol"], "NIFTY50", "NIFTY500"]
    r = rng.normal(0.0004, 0.008, (1900, 1)) + rng.normal(0, 0.01, (1900, len(cols)))
    px = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=cols)
    monkeypatch.setattr(prices, "load", lambda name="adj": px)
    funds = {"F1": {"name": "Fund One", "as_of": "2026-10-31", "nav": 50.0, "holdings": {"TCS": 0.4, "INE000000000": 0.3},
                    "sectors": {"INE000000000": "Power"}},
             "F2": {"name": "Fund Two", "as_of": "2026-10-31", "nav": 40.0, "holdings": {"TCS": 0.3, "ITC": 0.6}, "sectors": {}},
             "F3": {"name": "Mostly unknown", "as_of": "2026-10-31", "nav": 10.0, "holdings": {"TCS": 0.1}, "sectors": {}}}
    exp = [Exposure("INDIGO", "commodity", "aviation_turbine_fuel", -1, 0.4, 0.0, "e1"),
           Exposure("ASIANPAINT", "commodity", "monomers", -1, 0.2, 0.1, "e2")]
    ev = {"e1": Evidence("e1", "INDIGO", "aviation_turbine_fuel", "Aviation turbine fuel 9,410", 88, "INDIGO FY2024-25", 9410, "crore")}
    monkeypatch.setattr(store, "funds", lambda: funds)
    monkeypatch.setattr(store, "exposures", lambda: exp)
    monkeypatch.setattr(store, "evidence", lambda: ev)
    monkeypatch.setattr(store, "covered", lambda: {"INDIGO", "ASIANPAINT", "TCS"})
    monkeypatch.setenv("HL_API_KEYS", "demo-key,other-key")
    for f in (service._returns, service._last_close, service.data_date, service.benchmark_kind):
        f.cache_clear()
    yield TestClient(create_app(), raise_server_exceptions=False)
    for f in (service._returns, service._last_close, service.data_date, service.benchmark_kind):
        f.cache_clear()


def up(client, text=CSV, headers=K):
    return client.post("/api/v1/portfolio/upload", headers=headers, files={"file": ("p.csv", text, "text/csv")})


@pytest.fixture
def pid(client):
    r = up(client)
    assert r.status_code == 201, r.text
    return r.json()["portfolio_id"]


def test_health_is_open_and_docs_exist(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    spec = client.get("/api/v1/openapi.json").json()
    assert {"/api/v1/portfolio/upload", "/api/v1/portfolio/{portfolio_id}/exposures", "/api/v1/stress-test"} <= set(spec["paths"])


ROUTES = ["summary", "risk", "benchmark", "funds/overlap", "exposures", "insights", "graph"]


@pytest.mark.parametrize("route", ROUTES)
def test_every_route_works_and_is_protected(client, pid, route):
    url = f"/api/v1/portfolio/{pid}/{route}"
    assert client.get(url, headers=K).status_code == 200
    for h in ({}, {"X-API-Key": ""}, {"X-API-Key": "demo-ke"}, {"X-API-Key": "demo-key,other-key"}):
        r = client.get(url, headers=h)
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorised"


@pytest.mark.parametrize("route", ROUTES)
def test_other_user_cannot_see_portfolio(client, pid, route):
    other = client.get(f"/api/v1/portfolio/{pid}/{route}", headers={"X-API-Key": "other-key"})
    nope = client.get(f"/api/v1/portfolio/nope/{route}", headers=K)
    assert other.status_code == nope.status_code == 404
    assert other.json()["error"]["message"] == nope.json()["error"]["message"]     # no hint that it exists
    assert client.delete(f"/api/v1/portfolio/{pid}", headers={"X-API-Key": "other-key"}).status_code == 404
    body = {"portfolio_id": pid, "scenario": "covid_crash_2020"}
    assert client.post("/api/v1/stress-test", headers={"X-API-Key": "other-key"}, json=body).status_code == 404


def test_summary_numbers_agree_with_each_other(client, pid):
    s = client.get(f"/api/v1/portfolio/{pid}/summary", headers=K).json()
    lt = s["look_through"]
    assert sum(s["weights"].values()) == pytest.approx(1)
    assert sum(lt["weights"].values()) + lt["unknown"] + lt["cash"] == pytest.approx(1)
    assert sum(s["sectors"].values()) == pytest.approx(sum(lt["weights"].values()))
    assert 0 <= s["health"]["score"] <= 100 and len(s["health"]["parts"]) == 5
    assert s["coverage"]["unknown"] > 0 and s["coverage"]["disclosures"] < 1


def test_hidden_link_through_parent_and_evidence(client, pid):
    e = client.get(f"/api/v1/portfolio/{pid}/exposures", headers=K).json()
    crude = next(x for x in e["links"] if x["factor"] == "crude_oil")
    assert set(crude["holdings"]) == {"INDIGO", "ASIANPAINT"} and crude["net"] is None and crude["hidden"] > 0
    assert client.get("/api/v1/evidence/e1", headers=K).json()["page"] == 88
    assert client.get("/api/v1/evidence/zzz", headers=K).status_code == 404


def test_overlap_and_benchmark(client, pid):
    o = client.get(f"/api/v1/portfolio/{pid}/funds/overlap", headers=K).json()["pairs"]
    assert o == [{"a": "F1", "b": "F2", "overlap": pytest.approx(0.3)}]
    b = client.get(f"/api/v1/portfolio/{pid}/benchmark", headers=K).json()
    assert set(b["comparisons"]) == {"NIFTY50", "NIFTY500"}
    assert len({len(v) for v in b["growth"].values()}) == 1


def test_json_route_matches_csv_route(client, pid):
    body = {"holdings": [{"id": "tcs", "kind": "stock", "quantity": 10}, {"id": "INDIGO", "kind": "stock", "quantity": 10},
                         {"id": "ASIANPAINT", "kind": "stock", "quantity": 10}, {"id": "F1", "kind": "fund", "quantity": 5},
                         {"id": "F2", "kind": "fund", "quantity": 5}]}
    r = client.post("/api/v1/portfolio", headers=K, json=body)
    assert r.status_code == 201
    get = lambda p: client.get(f"/api/v1/portfolio/{p}/summary", headers=K).json()  # noqa: E731
    assert get(r.json()["portfolio_id"]) == get(pid)


@pytest.mark.parametrize("body,code", [
    ({"holdings": []}, "invalid_request"), ({}, "invalid_request"),
    ({"holdings": [{"id": "TCS", "kind": "bond", "quantity": 1}]}, "invalid_request"),
    ({"holdings": [{"id": "TCS", "kind": "stock", "quantity": -1}]}, "invalid_request"),
    ({"holdings": [{"id": "A,stock,1\nB", "kind": "stock", "quantity": 1}]}, "invalid_portfolio"),
    ({"holdings": [{"id": "NOTREAL", "kind": "stock", "quantity": 1}]}, "invalid_portfolio"),
    ({"holdings": [{"id": "F9", "kind": "fund", "quantity": 1}]}, "invalid_portfolio"),
])
def test_bad_json_is_rejected_cleanly(client, body, code):
    r = client.post("/api/v1/portfolio", headers=K, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == code and r.json()["error"]["request_id"]


@pytest.mark.parametrize("raw,status", [(b"", 422), (b"\xff\xfe\x00bad", 415), (b"id,kind,quantity\nTCS,stock,1\x00", 415),
                                        (b"id,kind,quantity\n=cmd|' /C calc'!A0,stock,1", 422), (b"x" * (MAX_UPLOAD + 1), 413),
                                        (b"y" * (MAX_UPLOAD + 50_000), 413)])
def test_bad_uploads(client, raw, status):
    r = client.post("/api/v1/portfolio/upload", headers=K, files={"file": ("p.csv", raw, "text/csv")})
    assert r.status_code == status and "error" in r.json()


def test_stress(client, pid):
    ok = client.post("/api/v1/stress-test", headers=K, json={"portfolio_id": pid, "scenario": "covid_crash_2020"})
    assert ok.status_code == 200 and "not a forecast" in ok.json()["note"] and 0 < ok.json()["covered"] < 1
    bad = client.post("/api/v1/stress-test", headers=K, json={"portfolio_id": pid, "scenario": "x"})
    assert bad.status_code == 422


def test_delete_removes(client, pid):
    assert client.delete(f"/api/v1/portfolio/{pid}", headers=K).status_code == 204
    assert client.get(f"/api/v1/portfolio/{pid}/summary", headers=K).status_code == 404


def test_rate_limit_is_per_key(client):
    c = TestClient(create_app(rate_limit=3))
    assert [c.get("/api/v1/instruments", headers=K).status_code for _ in range(4)] == [200, 200, 200, 429]
    r = c.get("/api/v1/instruments", headers=K)
    assert int(r.headers["Retry-After"]) >= 1
    assert c.get("/api/v1/instruments", headers={"X-API-Key": "other-key"}).status_code == 200


def test_errors_never_leak_internals(client, pid, monkeypatch):
    def boom(_):
        raise RuntimeError("secret path C:/Users/x and key gsk_123")
    monkeypatch.setattr(service, "analyse", boom)
    r = client.get(f"/api/v1/portfolio/{pid}/summary", headers=K)
    assert r.status_code == 500 and "secret" not in r.text and "gsk_" not in r.text and r.json()["error"]["request_id"]


def test_unknown_route_uses_the_same_error_format(client):
    r = client.get("/api/v1/nothing", headers=K)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found" and r.headers["X-Request-ID"]


def score_of(client, text):
    p = up(client, text).json()["portfolio_id"]
    return client.get(f"/api/v1/portfolio/{p}/summary", headers=K).json()["health"]


def part(h, name):
    return next(p for p in h["parts"] if p["name"] == name)


def test_unknown_holdings_never_improve_concentration(client):
    alone = part(score_of(client, "id,kind,quantity\nTCS,stock,10\n"), "concentration")["points"]
    # F3 is 90% unidentified and its only known stock is TCS: that must not look spread out
    diluted = part(score_of(client, "id,kind,quantity\nF3,fund,1000\n"), "concentration")["points"]
    assert alone == diluted == 0


def test_low_coverage_is_not_scored_as_safe(client):
    h = score_of(client, "id,kind,quantity\nITC,stock,1\nLT,stock,1\nNTPC,stock,1\n")     # none of these has been read
    assert part(h, "hidden_links")["points"] is None and "hidden_links" in h["note"]


def test_cash_only_has_no_score(client):
    assert score_of(client, "id,kind,quantity\nCASH,cash,100\n")["score"] is None


def test_stock_and_fund_only_edge_cases(client):
    for text in ("id,kind,quantity\nTCS,stock,1\n", "id,kind,quantity\nF1,fund,1\n", "id,kind,quantity\nCASH,cash,100\n"):
        p = up(client, text).json()["portfolio_id"]
        for route in ROUTES:
            assert client.get(f"/api/v1/portfolio/{p}/{route}", headers=K).status_code == 200, (text, route)


def test_ask_route(client, pid, monkeypatch):
    url = f"/api/v1/portfolio/{pid}/ask"
    monkeypatch.setattr(agent, "ask", lambda h, q: {"status": "answered", "n": len(h), "q": q})
    assert client.post(url, headers=K, json={"question": "hi"}).json() == {"status": "answered", "n": 5, "q": "hi"}
    assert client.post(url, json={"question": "hi"}).status_code == 401
    assert client.post(url, headers={"X-API-Key": "other-key"}, json={"question": "hi"}).status_code == 404
    assert client.post(url, headers=K, json={"question": ""}).status_code == 422
    assert client.post(url, headers=K, json={"question": "x" * 501}).status_code == 422


def test_kill_switch_stops_chat_but_not_the_dashboard(client, pid, monkeypatch):
    monkeypatch.setenv("LLM_ENABLED", "false")
    r = client.post(f"/api/v1/portfolio/{pid}/ask", headers=K, json={"question": "What is my risk?"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "assistant_unavailable"
    assert client.get("/api/v1/health").json()["llm_enabled"] is False
    for route in ROUTES:
        assert client.get(f"/api/v1/portfolio/{pid}/{route}", headers=K).status_code == 200


def test_question_rate_limit(client, pid, monkeypatch):
    monkeypatch.setattr(agent, "ask", lambda h, q: {})
    url = f"/api/v1/portfolio/{pid}/ask"
    assert [client.post(url, headers=K, json={"question": "hi"}).status_code for _ in range(11)].count(429) == 1


def test_every_real_tool_runs_on_a_real_portfolio(client, pid, monkeypatch):
    from hiddenlink.agent import tools
    from hiddenlink.engine.portfolio import parse_csv
    monkeypatch.setattr(llm, "chat", None)
    ctx = tools.Context(parse_csv(CSV))
    for spec in tools.SPECS:
        n = spec["function"]["name"]
        args = {"company": "IndiGo" if n == "search_filings" else "InterGlobe Aviation", "factor": "crude oil", "query": "fuel",
                "benchmark": "NIFTY50", "scenario": "covid_crash_2020"}
        assert tools.run(ctx, n, args), n
    text = " | ".join(f.text for f in ctx.facts.values())
    assert "by our own rule" in text and "page 88" in text and "overlap by 30.0%" in text


def test_graph_marks_rule_edges_and_unread_companies(client, pid):
    g = client.get(f"/api/v1/portfolio/{pid}/graph", headers=K).json()
    kinds = {n["id"]: n["kind"] for n in g["nodes"]}
    assert kinds["INDIGO"] == "holding" and kinds["crude_oil"] == "factor"
    assert {(e["source"], e["target"], e["derived"]) for e in g["edges"]} == {
        ("INDIGO", "aviation_turbine_fuel", False), ("ASIANPAINT", "monomers", False),
        ("aviation_turbine_fuel", "crude_oil", True), ("monomers", "crude_oil", True)}
    assert all(e["evidence_id"] for e in g["edges"] if not e["derived"])
    assert g["unread"] == ["ITC"]
    ids = set(kinds)
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])


def test_samples_all_load(client, monkeypatch):
    samples = client.get("/api/v1/samples", headers=K).json()["samples"]
    for s in samples:
        if ",fund," not in s["csv"]:
            assert up(client, s["csv"]).status_code == 201, s["id"]
    real = json.loads((PROCESSED / "funds.json").read_text(encoding="utf-8")) if (PROCESSED / "funds.json").exists() else None
    if real is None:
        pytest.skip("fund portfolios not built on this machine")
    monkeypatch.setattr(store, "funds", lambda: real)
    for s in samples:
        r = up(client, s["csv"])
        assert r.status_code == 201, (s["id"], r.text)
        lt = client.get(f"/api/v1/portfolio/{r.json()['portfolio_id']}/summary", headers=K).json()["look_through"]
        assert sum(lt["weights"].values()) + lt["cash"] + lt["unknown"] == pytest.approx(1)


def test_evaluation_reports_only_what_exists(client, tmp_path, monkeypatch):
    from hiddenlink.api import app as mod
    monkeypatch.setattr(mod, "PROCESSED", tmp_path)
    e = client.get("/api/v1/evaluation", headers=K).json()
    assert e["results"] == {} and e["evidence"]["checked_by_person"] == 0
    assert len(e["companies_read"]) + len(e["companies_not_read"]) == 30


def test_switch_needs_the_admin_key(client, monkeypatch):
    post = lambda h: client.post("/api/v1/assistant/switch", headers={**K, **h}, json={"enabled": False}).status_code  # noqa: E731
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.delenv("HL_ADMIN_KEY", raising=False)
    assert post({}) == 403 and post({"X-Admin-Key": ""}) == 403 and llm.enabled()
    monkeypatch.setenv("HL_ADMIN_KEY", "s3cret")
    assert post({"X-Admin-Key": "wrong"}) == 403 and llm.enabled()
    assert post({"X-Admin-Key": "s3cret"}) == 200 and not llm.enabled()


@pytest.mark.parametrize("path", ["/../.env", "/..%2f.env", "/%2e%2e/.env", "/assets/../../../.env", "/..\\.env", "/C:/Windows/win.ini"])
def test_site_never_serves_files_outside_the_build(client, path):
    r = client.get(path)
    assert "GROQ" not in r.text and "[fonts]" not in r.text


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" not in client.get("/api/v1/docs").headers


def test_one_worst_fall_everywhere(client, pid):
    get = lambda r: client.get(f"/api/v1/portfolio/{pid}/{r}", headers=K).json()  # noqa: E731
    risk, bench = get("risk")["risk"], get("benchmark")
    for c in bench["comparisons"].values():
        assert c["portfolio_max_drawdown"] == pytest.approx(risk["max_drawdown"]) and c["days"] == risk["days"]
        assert c["portfolio_vol"] == pytest.approx(risk["volatility"]) and c["portfolio_cagr"] == pytest.approx(risk["cagr"])
    assert min(bench["growth"]["drawdown"]) == pytest.approx(risk["max_drawdown"], abs=1e-3)


def test_instruments_names_holdings_outside_the_30(client):
    i = client.get("/api/v1/instruments", headers=K).json()
    assert i["funds"][0]["code"] == "F1" and "others" in i



def test_total_return_benchmarks_are_used_when_loaded(client, monkeypatch):
    base = prices.load()
    tri = base[["NIFTY50", "NIFTY500"]] * 1.5
    tri.columns = ["NIFTY50_TRI", "NIFTY500_TRI"]
    monkeypatch.setattr(prices, "load", lambda name="adj": base.join(tri))
    for f in (service._returns, service.benchmark_kind):
        f.cache_clear()
    assert client.get("/api/v1/health").json()["benchmarks"] == "total return"
    assert service.benchmark_kind() == "total return"
