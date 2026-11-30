# Decision 005: weight hidden links by how uncommon the risk is

Status: **applied on 27 Nov 2026**, after the locked tests, on my go-ahead. Reported as a post-test change.
Evidence: `data/processed/eval/e5.json` (weighted) and `e5_unweighted.json` (as first run).

## Problem found
The hidden-link score H_f = B_f × (1 − largest sector share) ignores how common a risk is. Accounting rules (the
financial-instruments note) make nearly every company report interest-rate and currency risk:

| Factor | Companies of 30 that disclose it |
|---|---|
| Interest rate | 29 |
| US dollar | 24 |
| Euro | 20 |
| Japanese yen | 13 |
| Pound sterling | 10 |
| Crude oil (with our jet fuel, diesel and polymer rules) | 7 |
| Coal | 6 |
| Aluminium, steel, gold and silver | 3 each |

So interest rates and the dollar led the list for almost any portfolio of a few stocks, while the risks that tell
you something about this particular portfolio came lower. E4 showed the same thing from prices: currency disclosures
showed no co-movement, because nearly everyone makes them.

## Options
1. Leave it, and explain in the interview.
2. Hide factors disclosed by more than N companies: a cliff, and it removes evidence.
3. **Multiply by (1 − c_f)**, where c_f is the share of companies read that disclose f, as inverse document frequency
   does in search. Nothing is removed; common risks drop down the list.

## Chosen: option 3
S_f = H_f × (1 − c_f). Used to rank links, for the insights and for the health score's hidden-links part. H_f and c_f
are still in the API. Market-wide risks such as rates are covered elsewhere: beta and the stress replays.

## Effect
- "Looks diversified" sample: crude oil 0.34 → 0.26 (first), euro 0.54 → 0.18, US dollar 0.76 → 0.15, interest rates
  0.76 → 0.03 (sixth). The health score's hidden-links part goes from 0 to 4 of 25.
- E5, same 1,000 portfolios: the score's correlation with future volatility and worst fall moved the right way on all
  6 comparisons after the reports (for example −0.378 → −0.448). Verdict unchanged: a diagnostic, not a predictor.
- E2 was not re-run; its answers used the old order.

## Limits
c_f depends on which companies were read. With a different set of companies it would change, and it should be
recomputed whenever companies are added.
