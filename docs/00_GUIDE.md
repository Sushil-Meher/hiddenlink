# HiddenLink: a guide to the project

*Arihant Capital, Round 2 (AI & ML Engineer), Project 1. Candidate ARH-EX-000019.*

This guide explains what HiddenLink does, how to try it, what each screen shows, where AI is and is not used, and how
it was tested. It takes about 15 minutes to read. The full detail is in the technical report
(`docs/05_TECHNICAL_REPORT.md`).

## 1. The idea in one minute

Most portfolio tools group holdings by sector. But companies in different sectors can depend on the same thing.

Take the sample portfolio **Looks diversified**: eight well-known stocks in six sectors. Four of them are a tyre maker
(Apollo Tyres), a consumer-goods maker (Hindustan Unilever), an adhesives maker (Pidilite) and an airline (IndiGo).
Each says in its own annual report that crude oil drives its costs. Together they are **half of the portfolio**, and a
sector chart cannot show it.

HiddenLink does four things:

1. **Reads** the FY2024-25 annual reports of 30 large Indian companies (11,243 pages) and records which company is
   exposed to which risk: commodities, currencies and interest rates. Every link keeps the sentence and page it came from.
2. **Opens mutual funds** (8 funds from PPFAS and Nippon India), so a fund counts as the stocks it holds.
3. **Measures** the portfolio: shared risks, concentration, volatility, worst fall, value at risk, and a 0-100 health
   score that explains each of its points.
4. **Answers questions** in plain English. Code checks every answer against calculated facts before it is shown.

It describes risk. It gives no investment advice and makes no price predictions.

## 2. Try it

Setup takes about five minutes (Python, Node, and a free Groq key or a local Ollama model). The steps are in the README
under "Quick start". Then open `http://localhost:8000` and pick a sample portfolio:

| Sample | What it is | Health | What stands out |
|---|---|---|---|
| Looks diversified | 8 stocks, 6 sectors | 49 | Crude oil runs through 4 holdings in 4 sectors: 50% of the money |
| Genuinely diversified | 10 stocks, 10 sectors | 52 | Well spread, but 8 of the 10 holdings disclose Japanese yen exposure, which costs it the hidden-link points |
| Group heavy | 4 stocks, 2 business groups | 38 | The Tata group is 66% of the portfolio; Tata Steel alone is 39% |
| Fund heavy | 3 funds + 2 stocks | 67 | Once the funds are opened, HDFC Bank is 22%: 16% held directly and 6% inside three funds |

You can also upload your own CSV with the columns `id,kind,quantity`, where kind is `stock`, `fund` or `cash`. Every
screen except Ask works without any AI model.

## 3. A tour of the six screens

### Overview

![Overview of the Looks diversified portfolio](screenshots/overview.png)

- **Health score** out of 100, in five parts. Each part gives its reason (see section 4).
- **What stands out**: insights made by fixed rules. Each shows the number that triggered it and links to its
  evidence. For Looks diversified the top insight is "4 holdings in 4 sectors share crude oil exposure".
- **Performance** against the Nifty 50 and Nifty 500 total-return indices, which include dividends, so the comparison
  is fair. Over three years, Looks diversified returned 10.2% a year, against 11.3% and 13.4%.

### Hidden links

![Hidden links, with crude oil selected](screenshots/hidden-links.png)

This is the exposure graph:

- your holdings are on the left, the risks they disclose are in the middle, and a common driver is on the right;
- line width is the holding's weight;
- a solid line means the company disclosed it. A dashed line is our own rule: for example, jet fuel → crude oil,
  because IndiGo reports aircraft fuel costs, not "crude oil".

Click any box to see the quote, the page and the evidence grade:

| Grade | Meaning | Links |
|---|---|---|
| A | A disclosed figure, for example HUL's table of Brent crude exposure, 29% hedged | 88 |
| B | A cost line in the accounts, for example IndiGo's aircraft fuel expenses | 3 |
| C | Stated in words, with no size, for example Apollo Tyres on crude prices and raw-material costs | 38 |

Shared risks are ranked by the hidden-link score (section 4).

### Risk

![Risk screen for Looks diversified](screenshots/risk.png)

Measured from three years of daily prices (756 trading days) with today's weights. For Looks diversified:

- **Volatility:** 15.4% a year; the recent forecast is 20.2%.
- **Worst fall:** 22.7%, from September 2024 to March 2025.
- **One-day value at risk (95%):** 1.58%, meaning 19 days out of 20 lost less than that. The expected shortfall, the
  average loss on the days beyond it, is 2.16%.
- **The same VaR at today's volatility:** 2.07%. This uses filtered historical simulation, added after the backtest
  in test E6.
- **Weight against share of risk:** IndiGo is 16% of the money but 23% of the risk.
- **Three real market falls replayed with today's weights:** the COVID crash of 2020 gives −30.8%.
- **A correlation heatmap** of how holdings move together.

### Funds

Each fund is opened from its monthly portfolio file (as of 31 Oct 2026), so you see what you really own:

- **Fund heavy:** HDFC Bank is 16.0% held directly plus 6.2% through three funds, so 22.1% in total.
- **Overlap** between two funds is the weight they hold in the same stocks. The Nippon India Nifty 50 index fund and
  Nippon India Large Cap Fund overlap by 61%.

### Ask

![Ask, with a checked and cited answer](screenshots/ask.png)

Ask in plain English, for example "Which of my holdings share crude oil risk?" or "How would the COVID crash hit me?".
The model does not answer from memory. Instead:

1. It calls tools (there are 8) that return numbered facts calculated by Python.
2. It writes sentences that cite those facts.
3. A verifier deletes any sentence that gives advice, or whose numbers, company names or citations are not in the
   facts it cites.

Click a citation number to see the fact and its source. When the reports do not say something, the answer says so.

### Trust

The full scorecard: every test, the target written down before testing, the result and a verdict, misses included.
The screen also lists the companies read, evidence counts by grade and known limits. An admin switch turns every AI
call off, and everything else keeps working.

## 4. How the main numbers are calculated

**Look-through weights.** A holding's weight is its value divided by the total value. A fund's weight is spread over
the stocks inside it:

```
stock weight = direct weight + sum over funds of (fund weight × the stock's weight in that fund)
```

**Hidden-link score**, for each risk shared by two or more holdings:

```
score = weight exposed × (1 − largest sector's share of it) × (1 − share of the 30 companies that report this risk)
```

- **Weight exposed** is how much of the portfolio discloses the risk.
- **The sector term** is zero when all of it sits in one sector. Two tyre makers sharing natural rubber is not hidden:
  a sector chart already shows it.
- **The last term** discounts risks that nearly every company reports. Accounting rules make 29 of 30 companies report
  interest-rate risk, so that tells you little about your portfolio.

Example, crude oil in Looks diversified: 0.50 × (1 − 0.32) × (1 − 0.23) = **0.26**. Interest rates touch 100% of the
portfolio but score only 0.03.

**Health score** (0-100). Each part moves in a straight line from zero points at its worst value to full points at
its best value:

| Part | Points | Zero points → full points | Looks diversified |
|---|---|---|---|
| Diversification | 25 | diversification ratio² 1 → 3.5 (all 30 stocks together reach 3.4) | 14 |
| Concentration | 20 | largest stock 30% → 8%, and concentration index 0.20 → 0.05 (half each) | 11 |
| Hidden links | 25 | largest hidden-link score 0.30 → 0.05 | 4 |
| Risk and falls | 20 | volatility 35% → 12%, and worst fall 45% → 12% (half each) | 15 |
| Fund overlap | 10 | highest overlap between two funds 70% → 20% | not scored |

A part that cannot be measured is left out and the rest is rescaled to 100 (here 44.2 of 90 gives 49). Missing data
never earns points.

## 5. Where AI is used, and where it is not

| Step | Done by |
|---|---|
| Reading your CSV, opening funds, every risk number, hidden-link scores, health score, insights | Python only, no AI |
| Reading tables and figures in annual reports | Rules: pattern matching on tables, rows and cost lines |
| Finding exposures stated in sentences | A local model (`qwen3:8b` through Ollama) proposes a link. Code accepts it only if the quote is word for word on the cited page, names the risk, and contains the amount when one is given |
| Answering questions (Ask) | Groq's free `openai/gpt-oss-120b`, falling back to the local `qwen3:8b`. The model chooses tools and writes sentences; Python supplies every number; a rule-based verifier checks every sentence |

All evaluations use the local model, so they can be repeated offline. Claude (Anthropic) was used as a development
assistant for code, and it drafted the reference labels and question templates. It is not part of the product.

**RAG and GraphRAG.** The Ask screen uses both:

- **Report search** is classic retrieval: it finds the report passages that best match the question (BM25 ranking).
- **The exposure graph** is GraphRAG. A question across holdings, such as "which of my stocks share crude-oil risk?",
  becomes a lookup and a sum over the graph, with evidence attached, instead of reading passages one company at a time.

Test E2 compares the two.

## 6. How it was tested

Every target was written down before testing. Five companies were used for development and eight were locked for
testing. The code was frozen with a hash manifest before the locked set was run. Misses are reported, not hidden.

| Test | Question | Result |
|---|---|---|
| E1 | Does it read the reports correctly? (8 locked companies) | Recall 13/15, target met. Precision 13/19 = 68%, target 90%, missed. Every quote is verified on its page |
| E2 | Does it answer questions correctly? (120 locked questions) | Declines all 20 unanswerable questions and gives no advice (10/10). Numbers right 13/20 in the frozen run and 19/20 after fixes; multi-step F1 0.62, then 0.72 (targets 0.98 and 0.80, missed) |
| E2 primary | Does the graph beat plain report search? | +0.15 F1 in the frozen run, not significant with 40 questions; +0.19 after the fixes, significant |
| E3 | Does the verifier catch wrong answers? | Caught 916 of 916 planted errors, with 0 false alarms on 484 harmless rewrites. Blind spot: an added "not" |
| E4 | Do the disclosed links show up in market prices? | Yes. After the reports, disclosing companies move with the commodity more than others (p = 0.003); the hidden crude-oil links hold up on their own (p = 0.025) |
| E5 | Does the health score predict risk? | It points the right way, but is no better than plain concentration: a diagnostic, not a predictor |
| E6 | Are the VaR forecasts right? | Plain historical VaR was too cautious (failed for 6 of 16 portfolios). Filtered historical VaR passed at 95% and 99% for all 16, and was added to the app |

There are also 301 automated tests, including property-based tests.

The frozen test run exposed three faults. I found them by reading the failed answers, fixed them, checked the fixes on
the development questions, and ran the test set again. Both runs are reported, and the frozen run stays the headline,
because the fixes came from reading test answers.

## 7. Honest limits

- **Coverage:** 30 companies and one year of reports (FY2024-25). Exposures may have changed since.
- **Extraction precision:** 68% on unseen reports, so some accepted links are extras. The evidence check guarantees
  that the quote is real, not that the exposure is large.
- **No sizes:** many reports name a commodity risk without an amount, so many links have no size (grade C).
- **Health score:** it describes the portfolio. In testing it did not predict later falls better than plain
  concentration.
- **Weights:** returns use today's weights over the whole period, not the portfolio as it really was.
- **Prices:** these come from Yahoo Finance (unofficial). The benchmarks are the official Nifty total-return indices.
- **Known issue:** revenue was misread for two companies (Maruti Suzuki and ITC), so the "% of revenue" tag on their
  links is wrong. No score uses it.
- **Labels and questions:** the reference labels and the 160 test questions were drafted by Claude. I checked a
  sample of labels against the PDFs: 4 of 5 quotes agreed, and the disagreement was fixed. Answer keys come from code,
  never from a model.

## 8. Glossary

| Term | Meaning |
|---|---|
| Exposure | A company's disclosed dependence on a risk factor, such as crude oil or the US dollar |
| Hidden link | A risk shared by holdings in different sectors, which a sector chart would not show |
| Look-through | Replacing each fund with the stocks it holds |
| Fund overlap | The weight two funds hold in the same stocks (the sum of the smaller weight of each common stock) |
| Volatility | How much the value swings in a year: the standard deviation of daily returns × √252 |
| EWMA volatility | The same, with recent days weighted more (each older day counts 6% less) |
| Worst fall (maximum drawdown) | The largest drop from a high to a later low |
| Value at risk (VaR), 95% | The one-day loss exceeded on only 5% of days in the history |
| Expected shortfall | The average loss on the days beyond the VaR |
| Filtered historical VaR | Past returns rescaled to today's volatility, keeping the real shape of history |
| Beta | How much the portfolio moves when the index moves 1% (0.80 against the Nifty 500 for Looks diversified) |
| Tracking error | How far the portfolio's yearly return typically differs from the index's |
| Share of risk | How much of the portfolio's swings come from one holding; all shares add up to 100% |
| Diversification ratio² | (average stock volatility ÷ portfolio volatility)², roughly the number of independent bets |
| Concentration index (HHI) | The sum of squared weights; 1 ÷ HHI is the number of equal holdings it behaves like |
| Total-return index | An index that includes reinvested dividends |
| Stress replay | A real past market fall, replayed with today's weights |
| Precision / recall | Of the links found, the share that are right / of the right links, the share found |
| F1 | A single score combining precision and recall |
| p-value | How likely a result this strong would be by chance alone |

## 9. Where to look next

| If you have | Look at |
|---|---|
| 5 minutes | `HiddenLink-Presentation.pptx` (14 slides), or sections 1-3 of this guide, then the app's Overview and Hidden links screens |
| 20 minutes | `README.md` and the app's Trust screen |
| 1 hour | `docs/05_TECHNICAL_REPORT.md` (results and error analysis), `docs/02_EVALUATION_AND_TESTING.md` (targets set in advance), `docs/decisions/` (five decision records) |

| Folder | What is in it |
|---|---|
| `backend/hiddenlink/` | `docs/` report reading and extraction, `engine/` risk, health score and graph, `agent/` tools and verifier, `api/` the FastAPI app |
| `backend/tests/` | 301 automated tests |
| `web/` | the React dashboard |
| `scripts/` | data download, extraction and the evaluations `eval_e1.py` to `eval_e6.py` |
| `data/reference/` | the 30 companies, risk factors, reference labels, test questions and sample portfolios |
| `data/processed/` | the data the app reads, and every evaluation result under `eval/` |
