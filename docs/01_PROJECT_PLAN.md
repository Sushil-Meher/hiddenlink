# HiddenLink: Portfolio Intelligence Engine

> Interface, LLM provider and timetable: see [03_TWO_DAY_PLAN.md](03_TWO_DAY_PLAN.md). Everything else here stands.

Project 1, Arihant Capital Round 2 (AI & ML Engineer). Plan v1, 25 Nov 2026.
"HiddenLink" is a working title.

## 1. The idea in one paragraph

Portfolio tools show sectors and past correlations. HiddenLink also reads what companies
themselves disclose (commodity, currency, interest-rate, customer and group links), builds an
evidence-backed graph, looks through mutual funds to the stocks inside them, and shows shared
risks that a sector chart cannot. Every claim carries a quote and page number, every number comes
from Python, and the links are tested against market data.

**What I will and will not claim.** GraphRAG over company filings already exists (AWS has
published an agentic version; MSCI researchers have a case study on a synthetic supply chain).
The contribution here is the combination: Indian mandated disclosures + fund look-through +
hedge-adjusted exposure + a verifier + statistical validation. Do not say "first ever".

## 2. How each selection criterion gets evidence

| Criterion in the email | Evidence I will show |
|---|---|
| Practical knowledge | Working engine, API, dashboard on real companies and funds |
| Problem-solving | Data problems log: what broke, options considered, what I chose |
| Thinking and innovation | Hidden-exposure measure, hedge adjustment, market validation |
| Execution | Tests, reproducible runs, evaluation report with confidence intervals |
| Ownership | Decision log written by me, checked reference labels, stated limitations |

Check whether AI assistance is allowed, and disclose it if asked. My label checks, metric weights
and final design choices must be mine.

## 3. Requirement coverage

| # | Brief | What I build | Where tested |
|---|---|---|---|
| 1 | Analyse stock and MF portfolios | CSV import, ISIN matching, fund look-through | T1, T2 |
| 2 | Health, diversification, sector, volatility, drawdown | Risk engine + transparent health score | T1, E5, E6 |
| 3 | Hidden risks, overlap, excess exposure | Exposure graph, overlap matrix, limit checks | E1, E4 |
| 4 | Nifty 50, Nifty 500, other benchmarks | TRI comparison, beta, tracking error, blended benchmark | T1 |
| 5 | Personalised, explainable insights | Rule-triggered insights with evidence cards | E2, E3 |
| 6 | Conversational interface | Tool-calling agent: graph + RAG + Python | E2, E3, T5 |
| 7 | Dashboard | React web app, 6 screens | T4, E7 |
| D | API | FastAPI with OpenAPI docs | T4 |

## 4. Why these five exposure types

Each maps to something companies must disclose, so the source is official rather than opinion.

| Type | Source in the annual report | Market check |
|---|---|---|
| Commodity | Corporate Governance Report, commodity-risk table (SEBI circular, 15 Nov 2018): exposure in INR, in quantity, % hedged | Commodity beta |
| Currency | Ind AS 107 market-risk note | USD/INR beta |
| Interest rate | Ind AS 107 market-risk note | Rate beta |
| Major customer | Ind AS 108 major-customer note (10% of revenue) | Residual correlation |
| Group / related party | Related-party note, shareholding | Residual correlation |

Known limits, to be stated openly:
- The commodity table covers only what the company's board policy calls material.
- Major customers usually need not be named, so this gives concentration more often than a link.
- Banks report under a different framework and need a separate template.
- "Regulation" was dropped: too vague to label consistently.
- Verify the exact Ind AS paragraphs on Day 1. The commodity-table fields were confirmed from a
  secondary copy (TaxGuru), not the SEBI original, and may since have moved into a master circular.

## 5. Scope

**30 companies** chosen before seeing results, spread so that links can cross sectors:

| Group | Companies |
|---|---|
| Paint, chemicals | Asian Paints, Pidilite |
| Tyres | MRF, Apollo Tyres |
| Airline | InterGlobe Aviation |
| Oil and gas | Reliance, ONGC, BPCL |
| Metals | Tata Steel, Hindalco |
| Auto | Maruti Suzuki, Bajaj Auto, M&M |
| FMCG | HUL, ITC, Nestle India, Britannia |
| IT | TCS, Infosys |
| Pharma | Sun Pharma, Dr Reddy's |
| Cement, infra, ports | UltraTech, L&T, Adani Ports |
| Power, mining | NTPC, Coal India |
| Financials | HDFC Bank, ICICI Bank, SBI, Bajaj Finance |

- **8 equity funds:** 2 large-cap, 2 flexi-cap, 1 mid-cap, 1 sector, 2 Nifty index funds.
- **4 sample portfolios:** Looks Diversified, Fund Heavy, Single Group, Genuinely Diversified (control).
- **Reports:** FY2024-25 for all 30 (needed for out-of-sample validation); FY2025-26 is a stretch
  goal for the live view. The UI always shows the "as of" date.
- **Coverage honesty:** funds hold many stocks outside the 30. Always show
  "exposure graph covers X% of this portfolio", and treat the rest as unknown, never as safe.

**Out of scope:** buy/sell advice, price prediction, live broker connection, real client data.

## 6. Architecture

```
 annual reports (PDF)          fund holdings (XLSX)     prices, NAV, indices
        |                              |                        |
  page router -> LLM extraction   look-through engine      data checks
        |  (schema, quote, page)       |                        |
  validation + human review            +-----------+------------+
        |                                          |
  exposure graph (NetworkX)  ------------->   risk engine (Python)
  text index (BM25 + vectors)                      |
        +---------------------+--------------------+
                              |
                    agent (tool calling)
                              |
                     claim verifier  -> pass / fix / "not enough evidence"
                              |
                 FastAPI  ->  React web app + chat
```

Design rules
1. The LLM never does arithmetic. Python tools calculate and the LLM explains.
2. No quote and page, no edge in the graph.
3. Missing data is shown as missing, never as zero.
4. PDFs and user text are data, never instructions.
5. A kill switch (`LLM_ENABLED=false`) turns off all LLM features; the dashboard still works.

**Why rule 5 matters now.** SEBI's chairman said on 14 Nov 2026 that AI guidelines covering
accountability and human oversight are coming; reports also mention kill switches. Final rules were
not found, so present this as readiness, not compliance.

### Agent tools
`get_portfolio`, `get_risk_metrics`, `get_benchmark_comparison`, `get_fund_overlap`,
`get_shared_exposures`, `trace_exposure_path`, `search_filings`, `run_stress_test`

## 7. Core calculations

| Measure | Definition |
|---|---|
| Look-through weight | `w_i = direct_i + sum_k(fund_k * holding_ik)` |
| Concentration | HHI `= sum(w_i^2)`; effective holdings `= 1/HHI` |
| Diversification ratio squared | `(sum(w_i * vol_i) / portfolio vol)^2` (replaced effective bets, see decisions/002) |
| Fund overlap | `sum(min(w_ia, w_ib))` |
| Breadth of factor f | `B_f = sum(w_i)` over holdings with material exposure to f |
| **Hidden link score** | `H_f = B_f * (1 - largest sector's share of B_f)` |
| Net exposure | `N_f = sum(w_i * d_if * m_if * (1 - h_if))` |
| Volatility, beta, drawdown, VaR/ES | Standard; EWMA and GARCH(1,1) forecasts |

`d` = direction (+1 gains, -1 loses when f rises), `m` = disclosed exposure / revenue capped at 1,
`h` = share hedged. `m` and `h` are used only when disclosed; otherwise only `B_f` is reported.
`N_f` is an index of exposure, not a forecast of loss.

Worked check for `H_f`: paint 14%, tyres 10%, airline 10% all share crude.
`B = 0.34`; largest sector share `= 0.14/0.34 = 0.412`; `H = 0.34 * 0.588 = 0.20`.
If all 34% were one sector, `H = 0`: the sector chart already shows it.

### Health score (0-100, weights fixed before testing)
Diversification 25, concentration 20, hidden links 25, risk and drawdown 20, fund overlap 10.
The UI shows each part's points and reason. E5 checks whether the score means anything.

## 8. Technology

| Part | Choice | Why |
|---|---|---|
| Language | Python 3.14 (installed; all packages resolve) | No extra install |
| PDF | PyMuPDF, pdfplumber for tables | Page and position kept for citations |
| Vectors | Small open embedding model on the GTX 1660 Ti (6 GB) | Local and free |
| Search | Qdrant local + BM25 + reranker | Hybrid handles exact terms and meaning |
| Graph | NetworkX + DuckDB | 30 companies do not need Neo4j |
| LLM | Ollama `qwen3:8b` behind one thin interface | Free, offline, private; see decisions/001 |
| Agent loop | My own loop on Ollama tool calling | I can explain and test every step |
| Optional LLM | Claude API adapter, off by default | Arihant can swap models without code changes |
| Serving | FastAPI + React, TypeScript, Vite, Tailwind | Proper product interface over a clear API |
| Quality | pytest, hypothesis, pandera, ruff, GitHub Actions | Testing plan needs them |

**Three roles, kept separate**

| Role | Who | Rule |
|---|---|---|
| Running product (chat, extraction, explanations) | Ollama `qwen3:8b` | No API key, no login, works offline |
| Development help (code, review, debugging) | Claude Code | Never called by the product |
| Answer key for evaluation | Me, by hand | No model involved |

Claude Code is not the product's backend: Anthropic asks products to use API keys, and a reviewer could not
run it without my login. The brief's "API" means **our own FastAPI endpoints**, not an LLM API.

**Design for a small model**
- Code first: parse the standard commodity table with rules; use the LLM for notes and free text.
- One page per call, JSON schema output, temperature 0.
- Evidence check in code: quote is on the page **and** contains the claimed amount and factor.
  Entries without an amount always go to human review.
- Context 8K tokens: retrieve at most 5 short passages.
- Insights are built from templates with computed numbers; the LLM only rephrases them, then they are verified.
- Advice questions are caught before the LLM and get a fixed, helpful response.

**Time estimate on this PC** (qwen3:8b, 17 s per page in the probe, about 37% on CPU): 30 reports x 40 pages is
about 5.6 hours, so run overnight and cache. 120 questions x 6 arms at an assumed 32 s each is about 6.4 hours.
LLM cost: zero.

**Reviewer without Ollama:** dashboard, risk engine, graph and template insights still work. A clearly labelled
"recorded answers" mode shows the chat.

## 9. Data sources and Day 1 checks

| Data | Source | Status |
|---|---|---|
| Annual reports | Company investor-relations pages, downloaded by hand | Not checked |
| Fund holdings | AMC monthly disclosures; AMFI portfolio-disclosure page | Page found, files not opened |
| NAV history | AMFI NAV history; fallback `captn3m0/historical-mf-data` (MIT) | Pages found; AMFI reportedly limits a download to 90 days |
| Index TRI | niftyindices.com historical reports | Page found; Nifty 500 TRI download not confirmed |
| Stock prices | `IITKGP/Nifty500_companies_5_years_data` (MIT, to 9 Jun 2026) plus a top-up source | Adjustment for splits/dividends not stated; **must check** |
| Crude, USD/INR, rates | To be chosen | Open |

No scraping of undocumented endpoints. Read each source's terms, save the source URL, date and
file hash in `data/manifest.csv`, and do not redistribute raw files in the public repository.

**Go/no-go at end of Day 2:** 5 reports yield commodity or FX evidence with page numbers, 3 fund
files parse, and prices pass the corporate-action check. If not, use the fallback in section 12.

## 10. Build plan

Replaced by the hour-by-hour schedule in [03_TWO_DAY_PLAN.md](03_TWO_DAY_PLAN.md).

## 11. Submission package
Expected deliverable in the brief: "Working AI portfolio analysis engine with dashboard, API and
explainable insights." Items 1-2 are the deliverable; 3-6 show the thinking. No format was given, so everything
must open with minimal setup.

1. Repository with one-command run, sample data and pre-built graph
2. Dashboard and API demo video (5 minutes)
3. Technical report (6-8 pages): problem, decisions, results, failures, limits
4. Evaluation report with confidence intervals
5. Decision log (`docs/decisions/`), one page per major choice
6. One-page Arihant Plus integration note: endpoints, data needed, privacy, costs

### Five-minute demo
1. "Looks Diversified" portfolio: many sectors, conventional view looks fine (40 s)
2. Same portfolio in HiddenLink: one shared driver across sectors (60 s)
3. Click the link, see the exact quote, page and hedge share (40 s)
4. Ask a multi-step question in chat and show the tool calls (60 s)
5. Ask something it cannot know, and it declines (30 s)
6. Kill switch off and on (20 s)
7. Evaluation page: what worked, what did not (50 s)

## 12. Risks and cut order

| Risk | Response |
|---|---|
| Reports vary too much to parse | Send the page image or PDF page to the model; hand-check |
| Too few links found | Report it; widen to disclosed input costs; keep fund look-through as the hero |
| Market validation finds nothing | Publish the null result and discuss sample size |
| Local model too weak on real pages | More rules, smaller chunks, human review; then consider a paid API |
| Local model too slow | Overnight cached runs, fewer arms, stream answers |
| Time short | Cut in this order: LLM rephrasing, customer links, FY26 reports, stress tests, rate exposure |

Never cut: citations, verifier, checked labels, honest evaluation.

## 13. Open decisions for me
1. Deadline: about 28 Nov 2026. Submission format was not given, so prepare repository, zip and video
2. LLM: settled, Ollama `qwen3:8b` (decisions/001)
3. Whether AI assistance must be disclosed
4. Public or private repository

## Sources
- SEBI commodity-risk circular, annexure fields: https://taxguru.in/?p=663678
- Circular copy on NSE: https://nsearchives.nseindia.com/content/equities/SEBI_Circular_15112018.pdf
- SEBI AI guidelines statement: https://yourstory.com/2026/11/sebi-issue-ai-usage-guidelines-investor-protection
- Connected Stocks (Anton and Polk, 2014): https://researchonline.lse.ac.uk/id/eprint/43098
- Economic Links (Cohen and Frazzini, 2008): https://ideas.repec.org/a/bla/jfinan/v63y2008i4p1977-2011.html
- Agentic GraphRAG for capital markets: https://aws.amazon.com/blogs/industries/agentic-graphrag-for-capital-markets
- Supply-chain graph agent case study: https://arxiv.org/abs/2510.01115
- Price dataset: https://huggingface.co/datasets/IITKGP/Nifty500_companies_5_years_data
- NAV archive: https://github.com/captn3m0/historical-mf-data
- AMFI: https://www.amfiindia.com/net-asset-value/nav-history and https://www.amfiindia.com/online-center/portfolio-disclosure
- Index data: https://niftyindices.com/reports/historical-data
