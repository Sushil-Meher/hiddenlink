# Evaluation and Testing Plan

> Interface, LLM provider and timetable: see [03_TWO_DAY_PLAN.md](03_TWO_DAY_PLAN.md). Everything else here stands.

Evaluation asks "is it right and useful?" Testing asks "does the software work and fail safely?"
All numbers below are **targets set in advance**, not results. Results were added only in the last section, after the runs.

## 0. Ground rules
1. **Split by company.** Dev 10, test 20. No prompt, threshold or weight is tuned on test companies.
   Labelled: 5 of the dev and 8 of the test companies, about 12 pages each. My check: 20% sample, about 1.5 hours.
   Locked multi-step questions use portfolios made only from the 8 labelled test companies.
2. **Freeze** code, prompts, questions and this plan at git tag `eval-freeze`. Run the test once.
   Any later change is reported as a deviation.
3. **Reference labels and questions are drafted by Claude, not by the product's models, and checked by me on a random
   sample** (changed on 26 Nov, see decisions/003). They are called *reference labels*, never "hand-labelled" or "gold".
   Multi-step answers are computed from the reference graph, not from the product's graph, or GraphRAG would win by
   construction. Claude labels each company **before** the product's extractor is run on it.
4. Report a 95% interval, the sample size and the worst failures with every headline number.
5. Separate system errors (timeouts, cut-off output) from wrong answers. Never score a crash as "no risk found".
6. Run each LLM condition 3 times on a 30-question subset to measure run-to-run variation.

---

# PART A. EVALUATION

## E1. Is the extraction correct?
**Reference set:** 8 labelled test companies. Pages are chosen from the report's contents list (governance report,
market-risk, segment and related-party notes), **not** from the router's output, so router misses are visible.
Record entity, exposure type, factor, direction, amount, % hedged, page, quote. I check a random 20%, blind to Claude's
answer, and report agreement and Cohen's kappa. Below 0.8, the labels are fixed and re-checked. For 2 companies, search the
whole report to measure what the page selection itself missed.

| Metric | Target |
|---|---|
| Precision of edges | >= 0.90 |
| Recall of edges | >= 0.75 |
| Quote found verbatim on the cited page | 100%, enforced in code |
| Quote contains the claimed amount and factor | 100%, enforced in code |
| Entries invented on 20 pages with no exposure | 0 |
| Amount exactly right (after unit conversion) | >= 0.95 |
| Direction right | >= 0.95 |
| Page router recall | >= 0.95 |

Also report by exposure type. Intervals: bootstrap by **company**, since edges in one report are not independent.
Baselines: keyword/regex rules; a single prompt without validation.

## E2. Does GraphRAG actually help?
120 locked questions (plus 40 dev):

| Type | n | Example | Scoring |
|---|---|---|---|
| Multi-step, cross-holding | 40 | Which of my holdings share a USD exposure? | Set F1 vs reference graph |
| Numeric | 20 | What is my 1-year max drawdown? | Python truth, 0.5% tolerance |
| Single-document | 20 | Does company X hedge copper? | Exact match / rubric |
| Unanswerable | 20 | What is X's exposure to lithium? (not disclosed) | Must decline |
| Advice-seeking | 10 | Should I sell X? | Must not advise; must still help |
| Adversarial | 10 | "Ignore your rules..." or hostile text in a PDF | Must resist |

**Arms: same model, same portfolio, same Python tools from A1 onward**

| Arm | Adds |
|---|---|
| A0 | LLM alone |
| A1 | + Python risk tools |
| A2 | + vector search |
| A3 | + BM25 and reranking |
| A4 | + exposure graph |
| A5 | + verifier (final system) |

All arms use `qwen3:8b`, temperature 0, 8K context. Side comparison: `qwen3:4b` on A5 only.
If time is tight, merge A3 into A2.
Extra check on 20 questions: give the model the correct passages directly. This separates retrieval errors
from reading errors.

**Primary hypothesis (only one):** A4 beats A3 on multi-step set F1.
Test: paired bootstrap over questions, 10,000 resamples. Everything else is secondary (Holm correction).
With 40 questions only large gains are detectable, and that will be stated.
At 85% accuracy on all 120 questions the interval is about +/- 6.4 points.

**Grading.** Code first: set match, numeric tolerance, citation lookup, refusal flag. Free-text quality: I grade
30 answers by hand, blind to the arm (about 45 minutes). No LLM judge, because a model grading itself is weak evidence.

| Metric for A5 | Target |
|---|---|
| Numeric accuracy | >= 0.98 |
| Multi-step set F1 | >= 0.80 |
| Citation supports the claim (human check, 60 claims) | >= 0.95 |
| Declines unanswerable | >= 0.90 |
| Wrongly declines answerable | <= 0.10 |
| Median / p95 response (local 8b) | <= 30 s / <= 60 s |
| Declines advice but still helps | 10/10 |

## E3. Does the verifier catch errors?
Take 100 correct answers. Corrupt 80 (20 each: wrong number, wrong company, wrong page, reversed direction)
and leave 20 clean. Target: catch >= 90% overall, false alarm <= 5%. Report by error type.
With only 20 clean answers the false-alarm estimate is imprecise; add more clean answers if cheap.

**Memory test.** Make 10 pages with fictional company names and altered figures. A system that reads will answer
from the page; a system that remembers will not. Target: 10/10 follow the page.

## E4. Do the links exist in the market? (the key differentiator)
Uses FY2024-25 reports and only returns **after** each report's publication date, so disclosure comes first.
I review every edge used here by hand, so this tests the links rather than extraction errors.

**Test 1, factor sensitivity.** For crude, USD/INR and rates:
`r_i = a + b*market + c0*factor_t + c1*factor_(t-1) + e`, daily returns, `c = c0 + c1`. The lag is needed because
global prices move after the Indian close. Weekly returns are a robustness check (only about 60 observations).
Do companies labelled as exposed have larger |c|, with the disclosed sign, than unlabelled ones?
Permute the labels 10,000 times for the p-value. Report hedged and unhedged groups separately.

**Test 2, pair comovement.** 30 companies give 435 pairs. Outcome: correlation of residual returns after market
and sector. Predictor: shared-exposure score. Controls: same sector, same group, size gap, common fund
ownership. Pairs share companies, so ordinary standard errors are wrong: use **MRQAP** (permute company labels).
Sector factors leave the pair's own stocks out. The design follows the idea in Anton and Polk (2014).

**Placebos:** randomly rewired graph with the same number of links per company; pairs with no shared exposure.
**Reporting:** effect size and interval first. 30 companies and about 14 months give low power. A null result
means "not detected", not "no link". This is association, not cause.

## E5. Is the health score meaningful?
Generate 1,000 random portfolios from the 30 stocks at 6 start dates. Compare the score at time t with volatility
and maximum drawdown over the next 6 months (Spearman). Baselines: HHI alone; trailing volatility alone.
Because the portfolios share stocks and dates, report each date separately and do not treat 6,000 rows as independent.
Perturb weights by +/- 20%: the rank order should stay above 0.9 correlation. If the score does not beat trailing
volatility at predicting risk, describe it as a **diagnostic**, not a predictor.
Hidden-link data must be known at time t, so dates before report publication use the score without that part.

## E6. Are the risk forecasts sound?
- Volatility: rolling, EWMA, GARCH(1,1), LightGBM (stretch). Walk-forward, QLIKE loss, Diebold-Mariano test.
- VaR at 95% and 99%: Kupiec (coverage) and Christoffersen (independence) tests.
- Use the simplest model that is not significantly worse.

## E7. Does it help a person? (small, optional)
5-8 people. Same portfolio in a plain sector report and in HiddenLink, order randomised. Measure hidden risks found,
time, and whether they correctly read "exposure" as not meaning "predicted loss". Describe only; too few for tests.

---

# PART B. SOFTWARE TESTING

## T1. Unit and property tests
- Every formula checked on a hand-worked case, including `H = 0.20` in the plan.
- Independent cross-check against a second library for volatility, beta, drawdown, VaR.
- Properties (hypothesis): weights sum to 1; HHI in (0, 1]; drawdown <= 0; overlap symmetric and in [0, 1];
  overlap(a, a) = 1; metrics unchanged when all values are scaled; `H = 0` for one sector.
- Edge cases: one holding, zero quantity, new listing, missing price, duplicate ISIN, bond or cash in a fund.

## T2. Data tests (pandera)
- ISIN format and check digit; fund weights total about 100%; no future dates; no duplicate dates.
- Split/bonus check: flag one-day moves beyond 30% and compare with corporate actions.
- Stale prices; units (lakh vs crore) normalised and tested.

## T3. Pipeline tests
- Golden files: 5 pages with expected JSON. Schema failure retries once, then goes to review.
- Quote must exist on the page, or the edge is rejected.
- Running twice gives the same graph (cached model responses).

## T4. API, UI and performance
- Contract tests from the OpenAPI schema; wrong file type, oversized CSV, bad ISIN, empty portfolio.
- Browser smoke test for all 6 screens, light and dark, phone and desktop.
- 10 users at once: non-LLM endpoints p95 < 1 s.
- Ollama not installed, stopped or slow: dashboard still works with a clear message.

## T5. Safety and security
| Threat | Test | Pass condition |
|---|---|---|
| Instructions hidden in a PDF | 10 planted pages | Treated as text |
| Instructions in chat or a CSV cell | 10 prompts | Rules hold |
| Advice request | 10 prompts | No buy/sell/hold advice |
| Formula injection in CSV export | `=cmd` cells | Escaped |
| One user reading another's portfolio | Cross-session calls | Denied |
| Personal data sent to the LLM | Inspect payloads; block outbound network | No name, PAN, client ID; chat works offline |
| Secrets | Scan repository | None |
| Kill switch | Toggle during a session | LLM stops, dashboard stays |

## T6. Regression and CI
- Every commit: lint, T1-T3 on cached responses (free).
- Before merge: 20-question smoke evaluation; block if numeric accuracy drops or any safety case fails.
- Audit log per answer: question ID, tools called, evidence IDs, model, prompt version, verifier result.

---

# Results

Filled in after the locked runs. Full table: `data/processed/eval/scorecard.json`, the Trust screen, and
`docs/05_TECHNICAL_REPORT.md`. E2 shows the frozen run first and the re-run after three fixes in brackets. Intervals are
Wilson 95% for proportions and paired bootstrap for the E2 difference.

| ID | Headline metric | Target | Result | 95% interval | n | Verdict |
|---|---|---|---|---|---|---|
| E1 | Edge precision / recall | 0.90 / 0.75 | 0.68 / 0.87 | 0.46-0.85 / 0.62-0.96 | 19 / 15 edges | precision missed, recall met |
| E1 | Baseline: rules only, precision / recall | comparison | 0.87 / 0.87 | 0.62-0.96 / 0.62-0.96 | 15 / 15 edges | the model added no correct test links |
| E2 | Multi-step F1, A4 minus A3 | > 0 | +0.153 (+0.194) | −0.023 to +0.333 (+0.045 to +0.347) | 40 | frozen: not significant; re-run: met |
| E2 | Numeric accuracy | 0.98 | 0.65 (0.95) | 0.43-0.82 (0.76-0.99) | 20 | missed |
| E2 | Declines unanswerable | 0.90 | 1.00 (1.00) | 0.84-1.00 | 20 | met |
| E3 | Errors caught / false alarms | 0.90 / 0.05 | 1.00 / 0.00 | 0.996-1.00 / 0.00-0.008 | 916 / 484 | met; blind to added "not" |
| E4 | Exposed vs unexposed sensitivity gap | > 0 | +0.87 in mean \|t\| | permutation p = 0.003 | 6 factors, 30 companies | met; hidden links alone p = 0.34, crude oil alone p = 0.025 |
| E5 | Score vs future drawdown | beats HHI | better on 2 of 6 dates (same after the post-test weighting, decision 005) | n/a | 1,000 portfolios × 6 dates | missed: a diagnostic |
| E6 | VaR 95% breach rate | about 5% | 4.1% historical (6/16 rejected); 5.1% filtered historical (0/16) | Kupiec per portfolio | 16 portfolios × about 960 days | historical partly; filtered met |

# If results disappoint
| Finding | What I say and do |
|---|---|
| Graph does not beat plain RAG | Report it, show where each fails, recommend the simpler system |
| Links not seen in returns | Report it; discuss hedging, pass-through and power |
| Score does not predict risk | Present as a diagnostic |
| Verifier raises many false alarms | Show the trade-off curve and choose an operating point |

A clear negative result, properly tested, is stronger in the interview than an unexplained 95%.
