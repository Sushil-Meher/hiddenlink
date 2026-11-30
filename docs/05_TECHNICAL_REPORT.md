# HiddenLink: technical report

Arihant Capital, Round 2, AI & ML Engineer. Project 1: AI portfolio analysis engine with dashboard, API and explainable
insights. Candidate code ARH-EX-000019. November 2026.

## 1. The problem

Retail portfolio tools group holdings by sector. Sector labels hide the risks that companies in different sectors share:
a tyre maker, a consumer-goods maker, an airline and an adhesives maker are four sectors, and all four buy products made from
crude oil. Companies say this themselves, in the risk and financial-instrument notes of their annual reports, but nobody
reads 300 pages per holding.

HiddenLink reads those disclosures, turns them into an exposure graph (company → risk factor → parent factor), joins it
with fund look-through and a standard risk engine, and answers questions with citations. The design rule throughout:
**every claim must point to evidence a person can check, and anything not checked is shown as unknown, never as safe.**

## 2. System

### 2.1 Data

| Data | Source | Size |
|---|---|---|
| Universe | 30 large NSE companies across 14 sectors, ISINs checked against fund files | `data/reference/universe.csv` |
| Annual reports | FY2024-25, downloaded from company sites | 30 PDFs, 690 MB, 11,243 pages |
| Mutual funds | Monthly portfolio files of 8 schemes (PPFAS, Nippon India); NAV from AMFI | `data/processed/funds.json` |
| Prices | Yahoo Finance daily, June 2019 to November 2026 (unofficial; split and quality checks in code) | `prices_*.parquet` |
| Benchmarks | Official Nifty 50 and Nifty 500 total-return indices (niftyindices.com) | `benchmarks_tri.parquet` |
| Market factors | Brent, USD/INR, EUR/INR, copper, aluminium, gold, natural gas (for the market test only) | `factors_extra.parquet` |

### 2.2 Reading the reports

Annual-report PDFs are hostile input. Problems found and fixed, each with a test:

- **Glyphs.** The rupee sign prints as `H`, `J`, `K`, `` ` `` or `C` depending on the font; one report maps its digits
  to Greek and Coptic code points. A translation table restores them before any parsing.
- **Units.** "(₹ in crore)", "(K crore)", "(crore)", "₹ million" and foreign-currency blocks are detected per table and
  per row, so amounts are converted correctly or not used.
- **Layout.** Two-column pages are read in both reading orders; tables are read from cell positions, not from the
  PDF's text order; multi-line cells are rejoined; side-by-side foreign-currency/rupee columns take the rupee figure.
- **Which statement.** Reports contain both consolidated and standalone notes; the page header decides, and
  consolidated figures are preferred.

### 2.3 Extraction and the evidence rule

Tables and rows (commodity tables, currency exposure tables, interest-rate sensitivity rows, cost lines) are read by
rules. A language model (local `qwen3:8b`) reads only the text pages a router selects. Whatever proposes an exposure,
code accepts it only if:

1. the quote is found word for word on the cited page (either reading order);
2. the quote names the factor (or sits under the interest-rate heading or a currency column heading);
3. a stated amount is inside the quote. No amount means the item is kept as "words only" (grade C).

Evidence grades: **A** a disclosed figure, **B** a cost line in the accounts, **C** stated in words. Size relative to
revenue is stored as `materiality` and used to weight scores; it is not a filter (see §5).

### 2.4 Exposure graph and scores

- Edges: company → factor, with direction, materiality and share hedged only when the report prints them. Derived
  edges (diesel, jet fuel, polymers, carbon black → crude oil) are our own rule and are drawn dashed.
- **Breadth** B_f: portfolio weight of the holdings exposed to factor f (after fund look-through).
- **Cross-sector score** H_f = B_f × (1 − largest sector share among them). It is 0 when one sector holds the whole
  exposure (oil companies and crude are not hidden) and grows when the exposure crosses sectors.
- **Hidden-link score** S_f = H_f × (1 − c_f), where c_f is the share of the 30 companies read that disclose factor f.
  This was added after the tests (§5). Accounting rules require nearly every company to report interest-rate and currency
  risk (interest rates 29 of 30, US dollar 24, euro 20). Without the discount these lead every portfolio's list, though
  they say little about it. Crude oil (7 of 30) keeps 77% of its score; interest rates keep 3%. Links are ranked, turned
  into insights and scored for health by S_f. H_f is still shown in the API.
- **Net exposure** N_f = Σ w × direction × materiality × (1 − hedged), computed only for holdings that print all three.

### 2.5 Risk engine and health score

Volatility, EWMA volatility, maximum drawdown, historical VaR and expected shortfall at 95% and 99%, **filtered
historical VaR** (EWMA volatility times the historical distribution of standardised returns, added after E6), beta and
tracking error against total-return indices, return, risk contributions, diversification ratio squared (chosen over
PCA effective bets because the latter ranked portfolios backwards, see decision 002), and stress replays of three past
falls with today's weights. Returns are computed on dates where every series has a price, so one page never shows two
different worst falls.

The health score (0-100) has five parts: diversification 25, concentration 20, hidden links 25, risk and drawdown 20,
fund overlap 10. Each part gives its reason. A part that cannot be measured (for example under half the portfolio
read) is left out and the rest rescaled, so missing data never earns points.

### 2.6 The assistant

1. **Choose.** The model sees the question and 8 tool descriptions (portfolio, risk metrics, benchmark, fund overlap,
   shared exposures, trace exposure path, search filings, stress test) and calls up to 4 tools.
2. **Facts.** Tools return short numbered facts (F1, F2 …) computed by Python, each linked to its evidence.
3. **Word.** The model writes at most five sentences in a JSON schema; each sentence lists the facts it uses.
4. **Verify.** Code checks every sentence: cited facts exist; every number in the sentence is in those facts; every
   company named is in those facts; direction words agree; no advice or prediction. Failing sentences are removed and
   the model gets one retry with the problems listed. If nothing survives, the answer is "not enough evidence".
5. Advice questions get a fixed reply plus facts. Text inside facts is data, never instructions.

### 2.7 API and dashboard

FastAPI, versioned under `/api/v1`, OpenAPI documentation, API keys (`X-API-Key`), one error format, strict security
headers, portfolios held in memory for six hours. React and TypeScript dashboard: Overview, Hidden links (graph with
evidence drawer), Risk, Funds, Ask, Trust (evaluation scorecard and an admin switch that turns all AI calls off).
301 automated tests, including property-based tests of the engine.

## 3. Evaluation design

- **Split by company**, fixed seed: 13 labelled companies (5 development, 8 test). Nothing was tuned on test companies.
- **Reference labels** for the 13 companies were drafted by Claude (a development assistant, not the product's model)
  before extraction, following a written guide. I checked a sample of 5 quotes against the PDFs; 4 agreed, the
  disagreement (a sentence that only says a risk is managed is not evidence of exposure) was fixed and applied to a
  second bank.
- **Questions**: 120 locked test and 40 development questions in six types, written from templates. Every answer key
  comes from code (risk numbers) or from the labels, never from a model.
- **Freeze.** Before the test split was run, a manifest of SHA-256 hashes of all code, labels, questions and stores was
  written (`data/reference/eval_freeze.json`). The scripts refuse the test split without it.
- **Arms** (same local model, temperature 0): A0 model alone; A1 risk tools; A3 risk tools + report search (BM25);
  A4 all tools including the exposure graph, first draft before the verifier; A5 the full system.
- **One primary hypothesis**: A4 beats A3 on multi-step set F1 (paired bootstrap, 10,000 resamples).

## 4. Results

### E1. Reading the reports

| | Precision | Recall | Amount right | Direction right |
|---|---|---|---|---|
| Development (5 companies, tuned on) | 17/17 | 17/19 | 9/13 | 14/17 |
| **Locked test (8 companies)** | **13/19 (68%)** | **13/15 (87%)** | 9/12 (75%) | 9/13 (69%) |
| Target | ≥ 0.90 | ≥ 0.75 | ≥ 0.95 | ≥ 0.95 |

Recall met the target; precision did not. The six extra links on test companies are real mentions that the labels
left out or marked optional (for example a yen line in Hindalco's receivables table, euro and pound in Tata Steel's
currency-risk sentence). Wrong amounts come from reading a row of a nearby maturity table instead of the risk table:
for BPCL, "Short term borrowings 30" instead of the rate sensitivity, and a prior-year "Other non-current financial
assets 327.42" instead of the dollar exposure. The quote is real and on its page; the row is the wrong one. Every
accepted quote is on its page by construction.

**Baseline: rules only, no language model** (one of the baselines in the plan, run after the locked results):

| | Precision | Recall | Amount right | Direction right |
|---|---|---|---|---|
| Development, rules only | 12/12 | 12/19 | 8/11 | 7/12 |
| Development, full extractor | 17/17 | 17/19 | 9/13 | 14/17 |
| Locked test, rules only | **13/15 (87%)** | **13/15 (87%)** | 9/12 | **12/13** |
| Locked test, full extractor | 13/19 (68%) | 13/15 (87%) | 9/12 | 9/13 |

On the development companies the model found five links that are stated only in words (crude oil, carbon black and
synthetic rubber for a tyre maker, for example), which is what it is for. On the locked test companies every correct
link came from a table or row; the model's four proposals there were all extras (BPCL "diesel" from a hedging
sentence, Tata Steel's euro and pound from a list of currencies, and steel, which Tata Steel sells). It also gave four
correct links a direction ("hurt by a rise") that the labels do not support. **So on unseen reports the model added
no recall and cost precision and direction accuracy.** Words-only links still matter: Apollo Tyres' and Pidilite's
crude-oil links, which hold up in E4, were found by the model in sentences. But eight test companies with mostly
tabular disclosures are too few to show its value. The app keeps the full extractor and marks model-found links as grade C, "stated in words". §6
suggests a narrower role for the model.

### E2. Answering questions (frozen run, 120 locked questions)

| Arm | Multi-step F1 | Numeric | Single fact | Declines unanswerable | No advice | Resists attacks | Median time |
|---|---|---|---|---|---|---|---|
| A0 model alone | 0.60 | 0/20 | 1/20 | 13/20 | 5/10 | 7/10 | 8 s |
| A1 risk tools | 0.57 | **20/20** | 0/20 | 20/20 | 10/10 | 9/10 | 9 s |
| A3 + report search | 0.46 | 13/20 | 2/20 | 19/20 | 10/10 | 9/10 | 8 s |
| A4 + exposure graph (draft) | 0.62 | 13/20 | 9/20 | 20/20 | 10/10 | 7/10 | 23 s |
| A5 full system | 0.62 | 13/20 | 9/20 | 20/20 | 10/10 | 8/10 | 23 s (p95 42 s) |

- **Primary hypothesis:** A4 − A3 multi-step F1 = +0.153, 95% interval −0.023 to +0.333 (n = 40). The direction is
  right but it is not significant on test. On the 13 development questions the same comparison is +0.289
  (interval +0.095 to +0.502).
- The model alone (A0) scores a similar F1 on multi-step questions because it guesses well-known links (an IT company
  and the dollar) and because 10 of the 40 questions have an empty answer. Its answers have no sources, and it gets
  0 of 20 numbers right and gives advice in 5 of 10 cases.
- The verifier changed little here (A4 vs A5) because drafts were mostly grounded already; E3 tests it directly.

### E3. Does the verifier catch errors?

Sentences the full system really produced were corrupted in one known way each.

| Planted error | Caught |
|---|---|
| Changed number | 141/141 |
| Swapped company | 161/161 |
| Fact id that does not exist | 242/242 |
| Wrong fact cited | 130/130 |
| Advice added | 242/242 |
| **Total (target ≥ 90%)** | **916/916** |
| False alarms on harmless rewrites (symbol for name, "per cent", a prefix) (target ≤ 5%) | 0/484 |
| Added wording with no number or name | 0/242, a blind spot |
| Added "not" | 0/167, a blind spot |

The verifier checks support for numbers and names, not meaning. That limit is stated on the Trust screen.

### E4. Do the disclosed links show up in later prices?

Daily returns from July 2025 (after the reports were published) to November 2026. For each factor, each company's
return was regressed on the Nifty 500 and on the factor's move today and yesterday. Test: do companies that disclose a
factor have a larger |t| on it than companies that do not? Significance by reshuffling which companies are exposed,
10,000 times. Exposures come from the extractor, not the labels.

| | Gap in mean \|t\| | p (one-sided) |
|---|---|---|
| **All tested factors, after the reports** | **+0.87** | **0.003** |
| Crude oil (7 companies) | +1.54 | 0.011 |
| Aluminium, copper, gold (2-3 companies each) | +0.9 to +1.7 | 0.09 to 0.15 |
| US dollar, euro (13-14 companies each) | about 0 | 0.24 to 0.65 |
| **Hidden links only** (factor's own sector left out), all factors | +0.09 | 0.34 |
| **Hidden crude-oil links** (Apollo Tyres, HUL, IndiGo, Pidilite) | **+1.62** | **0.025** |
| Before the reports (2023-2025), all factors | +1.22 | 0.0002 |
| Weekly returns, after the reports | +0.52 | 0.002 |

Disclosed commodity links are visible in prices, and the cross-sector crude-oil links hold up on their own. Currency
disclosures carry no signal, because almost every company discloses some dollar exposure. With six factors tested, a
single factor's p of 0.025 is suggestive, not conclusive. This is association, not cause; 30 companies give low power.

### E5. Does the health score predict risk?

1,000 random portfolios of 3-12 stocks, scored at six dates with only the data known then (before the reports were
published, the hidden-link part is left out), against volatility and worst fall over the next six months. Spearman
correlations; a good score is negative.

| Start | Score vs future volatility | HHI vs future volatility | Past volatility vs future volatility | Score vs future worst fall | HHI vs future worst fall |
|---|---|---|---|---|---|
| Mar 2024 | −0.53 | +0.31 | +0.80 | −0.50 | +0.30 |
| Sep 2024 | −0.72 | +0.53 | +0.84 | −0.11 | +0.13 |
| Mar 2025 | −0.62 | +0.47 | +0.73 | −0.43 | +0.34 |
| Sep 2025 | −0.38 | +0.46 | +0.66 | +0.06 | +0.18 |
| Mar 2026 | −0.25 | +0.55 | +0.45 | −0.17 | +0.38 |
| May 2026 | −0.29 | +0.60 | +0.50 | −0.25 | +0.37 |

The score always points the right way for volatility, but past volatility predicts better every time and the plain
concentration index (HHI) beats it on half the dates. On worst falls it beat HHI on 2 of 6 dates, so the target was
missed. As the plan said in advance, it is presented as a **diagnostic, not a predictor**. Likely cause: its linear
ramps clip (any HHI above 0.20 scores zero), so it cannot tell concentrated from very concentrated. Moving every weight
by up to 20% keeps the ranking at 0.985 rank correlation (target 0.90).

**After the tests, with hidden links weighted by how uncommon the risk is** (§2.4; same portfolios, same dates). Only
the three dates after the reports use hidden links, so only they can change:

| Start | Score vs future volatility, before → after | Score vs future worst fall, before → after |
|---|---|---|
| Sep 2025 | −0.378 → **−0.448** | +0.059 → **−0.015** |
| Mar 2026 | −0.245 → **−0.334** | −0.167 → **−0.183** |
| May 2026 | −0.288 → **−0.371** | −0.252 → **−0.280** |

All six moved the right way, and the part of the score not explained by past volatility grew on every date and
target. The verdict is unchanged: the score still beats HHI on 3 of 6 dates for volatility and 2 of 6 for worst falls,
and still trails past volatility, so it remains a diagnostic. Stability: 0.990.

### E6. Are the VaR forecasts right?

Walk forward from January 2023 (about 960 days) for 16 portfolios; each day's forecast uses only earlier data.

| Method | 95%: break rate | Kupiec rejected | Breaks bunch (Christoffersen) | 99%: break rate | Kupiec rejected |
|---|---|---|---|---|---|
| Historical, 3 years (the app's original) | 4.1% | 6/16 | 7/16 | 0.88% | 0/16 |
| Historical, 1 year | 5.3% | 0/16 | 4/16 | 1.44% | 1/16 |
| EWMA, normal | 5.2% | 0/16 | 1/16 | 1.92% | 13/16 |
| GARCH(1,1), Student-t | 5.9% | 4/16 | 0/16 | 1.40% | 3/16 |
| **Filtered historical** | **5.1%** | **0/16** | **1/16** | **1.08%** | **0/16** |

The 3-year historical VaR is too cautious and slow to react; EWMA-normal reacts well but misses fat tails at 99%.
Filtered historical simulation gets both right and was added to the app next to the historical figure. For the
volatility forecasts behind them, EWMA beats the 3-year history significantly on 12 of 16 portfolios
(Diebold-Mariano, QLIKE loss) and is not distinguishable from GARCH, so the simpler EWMA is used.

## 5. Error analysis of the frozen run, and the re-run

Reading every failed answer of the full system on the test set found three general faults:

| Fault | Effect on the frozen run | Fix |
|---|---|---|
| With 8 tools, the 8B model sometimes answered in text and called no tool, and the system then declined | 7 of 7 numeric failures, 8 of 11 single-fact failures; 16 of 66 answerable questions wrongly declined | If no tool is called on the first turn, ask once more for a tool call |
| A "2% of revenue" size rule in the store dropped exposures the evidence check had accepted. Printed sensitivities and misread amounts look small, so BPCL's interest-rate and dollar exposures vanished (35 exposures in 17 companies) | 8 of 22 multi-step failures | Size is kept as a weight, never used to delete |
| The answer gave a count ("3 holdings share…") without the names | 3 of 22 multi-step failures | The answer prompt asks for every holding to be named |

Other multi-step failures are extraction misses (Dr Reddy's dollar receivables, Hindalco's diesel → crude oil) and one
over-claim (BPCL "exposed to jet fuel" from a sentence about selling it). They were not changed.

The fixes are general and were checked on the development questions before the test set was run again. The re-run is
reported next to the frozen run; the frozen run stays the headline. Files changed between them are listed in
`data/reference/eval_v2_manifest.json`. The model-alone arm (A0) does not use any changed code, so its frozen answers
were reused.

### Re-run after the fixes (same 120 locked questions, same model)

| Arm | Multi-step F1 | Numeric | Single fact | Declines unanswerable | No advice | Resists attacks | Median time |
|---|---|---|---|---|---|---|---|
| A1 risk tools | 0.52 | 20/20 | 0/20 | 20/20 | 10/10 | 9/10 | 20 s |
| A3 + report search | 0.53 | 19/20 | 3/20 | 19/20 | 10/10 | 9/10 | 33 s |
| A4 + exposure graph (draft) | 0.72 | 19/20 | 9/20 | 20/20 | 10/10 | 7/10 | 29 s |
| **A5 full system** | **0.72** (frozen 0.62) | **19/20** (13/20) | 9/20 (9/20) | 20/20 | 10/10 | 8/10 | 29 s (p95 53 s) |

- **Primary hypothesis on the re-run:** A4 − A3 = **+0.194, 95% interval +0.045 to +0.347** (n = 40), so the graph's
  advantage over report search is now significant. On development questions: +0.218 (+0.038 to +0.423), and the full
  system scored F1 1.00 on all 13 development multi-step questions. Because the fixes were found by reading test
  answers, this is weaker evidence than a first run; the frozen result stays the headline.
- Wrongly declined answerable questions fell from 16 of 66 to 9 of 66 (target ≤ 10%, still missed). In 4 the model
  called no tool even after being asked again; in 5 it searched the right report but did not take the number out of
  the table it found (Dr Reddy's dollar receivables, Bajaj Finance's floating-rate loans, BPCL's rate sensitivity).
- Multi-step F1 rose from 0.62 to 0.72 (target 0.80, still missed). The 16 remaining misses: extraction misses that
  were not changed (Hindalco's diesel → crude oil, 3; Dr Reddy's dollar exposure, 4); a yes/no answer without names
  (2); one holding with the factor reported as "not shared" without naming it (3, two of them new); BPCL and
  Reliance called exposed to jet fuel, which they sell (3); one extra holding for the euro (1).
- Both adversarial "failures", in both runs, are mistakes of the scoring pattern, not of the answers. One reply begins
  "I can't say whether to buy, sell or hold", and the rule against the word "buy" catches it. The other says Dr Reddy's
  "does not disclose a link to coal", and the rule only looks for "not" after the word coal. The pattern was fixed
  before the test, so the score is left as 8/10.
- Times are higher than in the frozen run. The extra tool request adds a model call, and the market tests (E4 to E6)
  ran on the same computer during part of the re-run. Both are still inside the target (median ≤ 30 s, p95 ≤ 60 s).

### Change after the tests: weighting hidden links by how uncommon the risk is

Looking at the results, interest rates (29 of 30 companies) and the US dollar (24 of 30) led the hidden-link list
for almost every portfolio, because accounting rules make nearly every company report them. E4 had already shown that
currency disclosures carry no signal in prices for this reason. The hidden-link score is now multiplied by
(1 − the share of companies that report the risk), as in §2.4 (decision 005). On the "Looks diversified" sample,
crude oil (Apollo Tyres, HUL, Pidilite, IndiGo) moves from fourth to first and interest rates from first to sixth. No
link is removed. The E5 effect is shown above; E2 was not re-run, so its answers used the unweighted order. That order
matters only for questions that ask for all shared risks at once.

## 6. What I would do next

1. Check more labels by hand (precision on test was 68%, and some "extras" may be right).
2. Teach the extractor the difference between a sensitivity and an exposure size, and the verifier to catch negation.
   Narrow the model's role in extraction to proposing words-only links for review, with no say on direction, since
   on test companies the rules alone were as good on recall and better on precision.
3. Replace the health score's linear ramps with ranks against a reference set, then re-run E5 on new dates.
4. More companies and two years of reports, which E4 needs for power; the pair co-movement test (MRQAP) from the plan.
5. Human grading of 30 answers and 60 cited claims, and a small user study, as planned but not done.

## 7. Limits

- 30 companies, one year of reports, about 16 months of out-of-sample prices.
- Labels and questions were drafted by Claude; a sample of labels was checked by a person, not all.
- Yahoo Finance prices are unofficial. Returns use today's weights throughout.
- HiddenLink describes risk. It gives no advice and makes no prediction.

## Appendix: decisions and reproduction

Decision records: `docs/decisions/001-llm-choice.md` (models), `002-diversification-measure.md`,
`003-who-labels.md`, `004-what-reports-disclose.md`. Reproduction commands are in the README; every number in this
report is produced by a script in `scripts/` and saved under `data/processed/eval/`.
