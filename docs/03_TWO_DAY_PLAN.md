# HiddenLink: two-day schedule, full scope

26 Nov 2026. **Scope is exactly as in 01 and 02**: 30 companies, 5 exposure types, 8 funds, 4 sample portfolios,
120 locked + 40 dev questions, 13 labelled companies (drafted by Claude, sample checked by me: decisions/003), out-of-sample market validation, all of E1-E6.
This file changes only three things, at my request: the interface, the LLM provider and the timetable.

## 1. Interface (replaces Streamlit)

React + Vite + TypeScript + Tailwind. FastAPI serves the finished site, so a reviewer runs **one command, without Node**.

| Screen | What it does |
|---|---|
| Overview | Value, health score and why, top insights, performance vs Nifty 50 and Nifty 500 |
| Hidden links | Interactive graph: holdings - risk factor; click for quote, page and % hedged |
| Risk | Sector, concentration, volatility, drawdown, VaR, correlation |
| Funds | Look-through holdings and overlap matrix |
| Ask | Chat with visible tool calls, citations and verifier result |
| Trust | Evaluation results, coverage, data dates, kill switch |

Quality bar: light and dark, phone width, keyboard use, loading/empty/error states, colour never the only signal.

**Our API:** `POST /portfolio/upload`, `GET /portfolio/{id}/summary`, `/risk`, `/benchmark`, `/funds/overlap`,
`/exposures`, `/insights`, `POST /portfolio/{id}/ask`, `POST /stress-test`, `GET /evidence/{id}`, `GET /health`.
Under `/api/v1`, with OpenAPI docs, API-key header, rate limit, request ID and one error format.

## 2. LLM provider

| Role | Provider and model | Why |
|---|---|---|
| Chat in the demo | Groq `openai/gpt-oss-120b` | Free, tool calling, not retained by default |
| Backup, and the whole evaluation | Ollama `qwen3:8b` | No limits, private, already tested |
| Extraction | Table rules first, then Ollama overnight; Gemini Flash optional | Google uses free-tier content, so **public PDFs only, never portfolios** |

Groq's published table shows 30 requests/min, 1,000/day, 8K tokens/min and 200K tokens/day for this model, but the page
did not make clear whether that is the free plan. Check the console. At about 4K tokens a question that is
around 50 questions a day, so the 120-question, 6-arm evaluation cannot run there.

Keys live in `.env` (git-ignored). I create accounts and paste keys myself; never in chat or code.

## 3. Schedule (48 h)

| Hours | Build | Me, in parallel | Gate |
|---|---|---|---|
| 0-3 | Environment, risk engine, prices, tests | Download 30 reports and 8 fund files | T1 green, price checks pass |
| 3-8 | Page finder, table rules, extraction, evidence check | Check 20% of the dev labels (30 min) | Dev edges have supporting quotes |
| 8-11 | Graph, look-through, API, contract tests | Learn the risk formulas | T4 green |
| 11-18 | Sleep. All 30 reports extracted overnight (about 5.6 h) | | Cached results |
| 18-25 | Web app, all six screens | Check 20% of the test labels (1 h); review flagged edges | Usable on real data |
| 25-30 | Search, agent, verifier, provider switch, safety tests | Check 30 of the 160 questions (45 min) | T5 green |
| 30-32 | Freeze (`eval-freeze` tag), start the evaluation | Grade 30 answers blind (45 min) | Run started |
| 32-39 | Sleep. Evaluation runs (about 6.4 h) | | Results saved |
| 39-44 | E4, E5, E6, results into Trust screen and report | Decision log in my own words | Good or bad, reported |
| 44-48 | README, video, zip, clean-machine run | Rehearse interview | Runs from scratch elsewhere |

### Two honest constraints
1. **My checking (about 3 hours) cannot be skipped.** Claude drafts the labels and questions; unchecked ones are
   reported as not verified by a person. Numbers are never filled in to hit the plan.
2. **Two machine jobs need a night each.** Extraction must start by hour 11 and the evaluation by hour 32.
   The PC has to stay on and awake.

Checkpoints at hours 8, 18 and 30: compare with the gates above and tell me plainly if something is slipping.

## 4. Data

- **Annual reports:** FY2024-25 for all 30 (market validation needs returns after publication). FY2025-26 stays a
  stretch goal, as before. Save in `data/raw/annual_reports/FY25/` as `SYMBOL.pdf`.
- **Funds:** 8 published month-end portfolios in `data/raw/funds/`.
- **Prices:** `yfinance` (unofficial; personal/research use, not redistributed) with the checks in T2.
- **Benchmarks:** Nifty 50 and Nifty 500 total-return series from https://niftyindices.com/reports/historical-data
- Some sites (Infosys, Hindalco, HUL, NSE archive) refuse automated access. Those are downloaded by hand.
