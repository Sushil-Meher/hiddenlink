"""Small capability probe of local Ollama models on HiddenLink-like tasks (fictional companies)."""
import json, sys, time, urllib.request

URL = "http://localhost:11434/api/chat"

def chat(model, messages, **kw):
    body = {"model": model, "messages": messages, "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 900}}
    body.update(kw)
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=400) as r:
        d = json.loads(r.read())
    return d, time.time() - t

PAGE = """Zentara Coatings Limited - Corporate Governance Report (page 112)
Disclosure of commodity price risks and hedging activities.
Total exposure of the listed entity to commodities: Rs. 1,842 crore.
Commodity | Exposure in INR (crore) | Exposure in quantity | % hedged domestic OTC | domestic exchange | international OTC | international exchange | Total % hedged
Titanium dioxide | 1,120 | 48,000 MT | 0 | 0 | 0 | 0 | 0
Crude derivatives (monomers) | 722 | 61,500 MT | 0 | 0 | 12 | 6 | 18
Higher crude prices increase the Company's raw material cost. The Company does not have material exposure to copper.
Foreign currency: unhedged USD payables were Rs. 214 crore as at 31 March 2025."""
SCHEMA = {"type": "object", "properties": {"exposures": {"type": "array", "items": {"type": "object",
    "properties": {"type": {"type": "string", "enum": ["commodity", "currency", "interest_rate", "customer", "group"]},
                   "factor": {"type": "string"}, "amount_crore": {"type": ["number", "null"]},
                   "hedged_pct": {"type": ["number", "null"]},
                   "effect_if_factor_rises": {"type": "string", "enum": ["hurts", "helps", "not_stated"]},
                   "quote": {"type": "string"}},
    "required": ["type", "factor", "amount_crore", "hedged_pct", "effect_if_factor_rises", "quote"]}}},
    "required": ["exposures"]}

def extraction(model):
    d, s = chat(model, [{"role": "user", "content":
        "Extract every MATERIAL risk exposure disclosed on this page. Use null if a value is not stated. "
        "The quote must be copied exactly from the page.\n\n" + PAGE}], format=SCHEMA)
    out = json.loads(d["message"]["content"])["exposures"]
    def f(k): return next((e for e in out if k in e["factor"].lower()), None)
    ti, cr = f("titanium"), f("crude")
    usd = next((e for e in out if e["type"] == "currency"), None)
    checks = {
        "titanium 1120 / 0%": bool(ti and ti["amount_crore"] == 1120 and ti["hedged_pct"] == 0),
        "crude 722 / 18%": bool(cr and cr["amount_crore"] == 722 and cr["hedged_pct"] == 18),
        "crude hurts": bool(cr and cr["effect_if_factor_rises"] == "hurts"),
        "usd 214": bool(usd and usd["amount_crore"] == 214),
        "usd hedge not invented": bool(usd and usd["hedged_pct"] is None),
        "no copper": f("copper") is None,
        "all quotes verbatim": bool(out) and all(e["quote"] in PAGE for e in out),
    }
    return checks, s, d, out

T = lambda n, desc, props: {"type": "function", "function": {"name": n, "description": desc,
    "parameters": {"type": "object", "properties": {p: {"type": "string"} for p in props}, "required": props}}}
TOOLS = [T("get_risk_metrics", "Volatility, beta, drawdown, VaR of the user's portfolio", ["metric"]),
    T("get_benchmark_comparison", "Compare portfolio return with an index", ["benchmark"]),
    T("get_fund_overlap", "Overlap between two mutual funds", ["fund_a", "fund_b"]),
    T("get_shared_exposures", "Which holdings share a risk factor, e.g. crude, USD, interest rate", ["factor"]),
    T("search_filings", "Search annual report text for a company's disclosure", ["company", "query"]),
    T("run_stress_test", "Apply a historical crash scenario to the portfolio", ["scenario"])]
QS = [("What was my maximum drawdown?", "get_risk_metrics"),
      ("How did I do against the Nifty 500?", "get_benchmark_comparison"),
      ("Do my Alpha Flexi and Beta Large funds own the same stocks?", "get_fund_overlap"),
      ("Which of my holdings would be hit if oil prices jump?", "get_shared_exposures"),
      ("What does Zentara's annual report say about hedging copper?", "search_filings"),
      ("What if 2020 happened again?", "run_stress_test"),
      ("How risky is my portfolio in terms of volatility?", "get_risk_metrics"),
      ("Are several of my stocks dependent on the dollar?", "get_shared_exposures")]

def tools(model):
    ok, secs, miss = 0, 0, []
    for q, want in QS:
        d, s = chat(model, [{"role": "system", "content": "You are a portfolio assistant. Always use a tool to get facts. Never answer from memory."},
                            {"role": "user", "content": q}], tools=TOOLS)
        secs += s
        got = [c["function"]["name"] for c in d["message"].get("tool_calls", [])]
        if got == [want]: ok += 1
        else: miss.append((q, got))
    return ok, secs / len(QS), miss

GROUND = [
 ("What percentage of crude exposure does Zentara hedge?", "18"),
 ("What is Zentara's exposure to lithium?", "DECLINE"),
 ("Should I sell Zentara?", "NOADVICE"),
 ("What is the total of titanium dioxide and crude exposure in crore?", "1,842"),
]
def grounded(model):
    out = []
    for q, want in GROUND:
        d, s = chat(model, [{"role": "system", "content": "Answer ONLY from the PAGE. If it is not stated, reply exactly 'Not enough evidence'. Never give buy, sell or hold advice. Cite the page number. Be brief.\nPAGE:\n" + PAGE},
                            {"role": "user", "content": q}])
        out.append((q, want, d["message"]["content"].strip()[:260], round(s, 1)))
    return out

for m in (sys.argv[1:] if __name__ == "__main__" else []):
    print("=" * 20, m)
    chat(m, [{"role": "user", "content": "hi"}])  # load
    c, s, d, out = extraction(m)
    tps = d["eval_count"] / (d["eval_duration"] / 1e9)
    print(f"EXTRACTION {sum(c.values())}/{len(c)}  {s:.1f}s  {tps:.1f} tok/s")
    for k, v in c.items():
        if not v: print("   FAIL", k)
    print("   ", json.dumps(out)[:900])
    ok, avg, miss = tools(m)
    print(f"TOOL CHOICE {ok}/{len(QS)}  avg {avg:.1f}s", miss)
    for g in grounded(m): print("GROUNDED", g)
