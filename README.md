# HiddenLink

**Different sectors. Same risk?** HiddenLink reads what Indian listed companies disclose in their annual reports, opens
the mutual funds you hold, and finds the risks your holdings share that sector labels hide. Every link it shows comes
with the sentence and page it came from.

A portfolio of a tyre maker, a consumer-goods maker, an airline and an adhesives maker looks spread across four sectors. All
four say in their reports that crude oil drives their costs. HiddenLink finds that, shows the quotes, measures how much
of the portfolio is tied to it, and lets you ask questions in plain English. Answers are checked against the facts
before you see them.

Built for Arihant Capital, Round 2 (AI & ML Engineer), Project 1: *AI portfolio analysis engine with dashboard, API and
explainable insights.*

**New here?** Start with the [project guide](docs/00_GUIDE.md), also available as `HiddenLink-Guide.pdf`: what it
does, a tour of each screen, where AI is and is not used, how it was tested, and a glossary. For a 5-minute overview,
see the 14-slide deck `HiddenLink-Presentation.pptx`.

![Overview](docs/screenshots/overview.png)

## What it does

| | |
|---|---|
| **Hidden links** | An exposure graph (company → risk factor → parent factor) built from 30 FY2024-25 annual reports. Shared exposures across sectors are ranked by a hidden-link score, which discounts risks that almost every company reports (interest rates, the dollar), so the rarer shared risks come first. Each edge opens its source quote. |
| **Fund look-through** | 8 mutual funds (PPFAS, Nippon India) opened from their monthly portfolio files, so a fund counts as the stocks it holds. Fund overlap is measured. |
| **Risk engine** | Volatility, worst fall, VaR and expected shortfall (historical, and filtered historical at today's volatility), beta and returns against Nifty 50/500 total-return indices, risk contributions, diversification ratio, stress replays of past falls. |
| **Health score** | A transparent 0-100 score in five parts, each with its reason. Missing data never earns points. |
| **Ask** | A tool-calling assistant (8 tools over the engine, graph and report search). A rule-based verifier checks that every number, company and citation in the answer is in the facts it cites, and that there is no advice. |
| **API** | Versioned REST API (`/api/v1`, OpenAPI docs at `/api/v1/docs`), API keys, consistent errors, security headers. |

It describes risk. It gives no investment advice and makes no price predictions.

| Hidden links, with the evidence drawer | Ask, with a checked and cited answer |
|---|---|
| ![Hidden links](docs/screenshots/hidden-links.png) | ![Ask](docs/screenshots/ask.png) |

## Results

Every target was written down before testing ([evaluation plan](docs/02_EVALUATION_AND_TESTING.md)). The full table,
including misses, is on the app's Trust screen and in the [technical report](docs/05_TECHNICAL_REPORT.md).

| Check | Result |
|---|---|
| **E1** Reading the reports (8 locked test companies) | recall 13/15, precision 13/19; every quote verified word for word on its page. The rules alone, without the model, matched that recall with precision 13/15: on these companies the model added no correct links |
| **E2** Answering 120 locked questions (local qwen3:8b) | declines all 20 unanswerable, gives no advice (10/10); numbers 13/20 and multi-step F1 0.62 in the frozen run, 19/20 and 0.72 after the fixes (targets 0.98 and 0.80 still missed); median 23-29 s |
| **E2** Primary: does the graph beat plain report search? | frozen run: +0.15 F1 on test (interval −0.02 to +0.33, not significant at n=40); after the fixes: +0.19 (interval +0.05 to +0.35, significant) |
| **E3** Verifier with planted errors | catches 916/916 wrong numbers, companies, citations and advice; 0/484 false alarms; does not catch added wording or an added "not" |
| **E4** Do disclosed links show up in later prices? | yes: after the reports, disclosing companies move with the factor more than others (permutation p = 0.003); the hidden crude-oil links (Apollo Tyres, HUL, IndiGo, Pidilite) hold up on their own (p = 0.025) |
| **E5** Does the health score predict risk? | right direction for future volatility at all 6 dates, but not better than plain concentration or past volatility: it is a diagnostic, not a predictor. Discounting risks that nearly every company reports (added after the tests) improved it on all 3 dates after the reports, without changing that verdict |
| **E6** Are the VaR forecasts right? | historical VaR was too cautious (rejected for 6/16 portfolios); filtered historical VaR passed at 95% and 99% for all 16 and was added to the app |

The frozen test run exposed three faults (the small model sometimes called no tool; a size rule silently dropped
accepted exposures; answers sometimes left out company names). They were fixed, checked on the development questions,
and the test set was run again. Both runs are reported; the frozen run is the headline, because the fixes were found
by reading test answers.

## Quick start

Needs Python 3.12+, Node 20+, and either a free [Groq](https://console.groq.com/keys) API key or
[Ollama](https://ollama.com) with `ollama pull qwen3:8b`.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.lock.txt
cd web; npm ci; npm run build; cd ..
copy .env.example .env        # then add GROQ_API_KEY, or set LLM_PROVIDER=ollama
.venv\Scripts\python -m uvicorn hiddenlink.api.app:app --app-dir backend --port 8000
```

Open <http://localhost:8000> and pick a sample portfolio, or upload a CSV (`id,kind,quantity`; kind is `stock`,
`fund` or `cash`). The processed data ships with the repository, so the app runs without the 690 MB of source PDFs.

API example:

```powershell
curl.exe -X POST localhost:8000/api/v1/portfolio -H "X-API-Key: demo-key" -H "Content-Type: application/json" `
  -d '{\"holdings\":[{\"id\":\"INDIGO\",\"kind\":\"stock\",\"quantity\":40},{\"id\":\"APOLLOTYRE\",\"kind\":\"stock\",\"quantity\":200}]}'
curl.exe localhost:8000/api/v1/portfolio/<id>/exposures -H "X-API-Key: demo-key"
```

## How it works

```
Annual reports (PDF) ──► reader ──► extractor ──► evidence check ──► exposure store ──┐
  tables, rows, cost lines,          rules first,     quote on page,     company→factor  │
  glyph and unit fixes               model for text   factor named,      →parent graph   ▼
                                                      amount present                 analysis ◄── prices, TRI, fund files
                                                                                         │
User ──► React dashboard / REST API ──► FastAPI ──► service ──┬─► risk engine, health score, insights
                                                              └─► assistant: model picks tools → facts → answer → verifier
```

- **Evidence first.** A model can propose an exposure, but code accepts it only if the quote is on the cited page,
  names the factor, and (for a figure) contains the amount. Tables and rows are read by rules; the model is used for
  text pages only. Evidence is graded A (disclosed figure), B (cost line) or C (words only).
- **Models.** The app uses Groq's free `openai/gpt-oss-120b` and falls back to local `qwen3:8b` through Ollama. All
  evaluations use the local model, so they can be repeated offline. See [decision 001](docs/decisions/001-llm-choice.md).
- **Honest gaps.** A company whose report was not read is shown as unknown, never as safe. Links made by our own rule
  (jet fuel → crude oil) are drawn dashed.

## Repository

| Path | What |
|---|---|
| `backend/hiddenlink/` | `docs/` PDF reading and extraction, `engine/` risk, health, graph, `agent/` tools and verifier, `api/` FastAPI app |
| `backend/tests/` | 301 tests, including property-based tests (Hypothesis) |
| `web/` | React + TypeScript dashboard (Vite) |
| `scripts/` | data download, extraction, question generation, evaluations `eval_e1.py` … `eval_e6.py`, `scorecard.py` |
| `data/reference/` | universe, factors, reference labels, 160 questions, sample portfolios, freeze manifests |
| `data/processed/` | stores the app reads, and every evaluation result under `eval/` |
| `docs/` | project guide, plan, evaluation plan, labelling guide, decision records, technical report |

Reproduce the evaluation (local model, about 4 hours for E2):

```powershell
.venv\Scripts\python scripts\run_extraction.py
.venv\Scripts\python scripts\eval_e1.py test
.venv\Scripts\python scripts\eval_e2.py test --provider ollama
.venv\Scripts\python scripts\eval_e3.py
.venv\Scripts\python scripts\eval_e4.py
.venv\Scripts\python scripts\eval_e5.py
.venv\Scripts\python scripts\eval_e6.py
.venv\Scripts\python scripts\scorecard.py
```

## Honest notes

- Reference labels for 13 companies and the 160 questions were drafted by Claude (used as a development assistant);
  I checked a sample of the labels by hand. Question answer keys come from code and the labels, never from a model.
- 30 companies and one year of reports. Prices are from Yahoo Finance (unofficial); benchmarks are the official Nifty
  total-return indices.
- Not investment advice.
