# Decision 002: how to measure diversification

Status: **applied on 26 Nov 2026** by Claude, after I asked it to do the work itself. Awaiting my confirmation; reversible until `eval-freeze`. Date: 26 Nov 2026. Evidence: `experiments/diversification_measures.py`
(744-756 trading days to 23 Nov 2026).

## Problem found
The plan's measure (entropy of principal components on raw returns) is worth 25 of 100 health points. On real prices
it gave 1.14 for the diversified control and 1.29 for the group-heavy portfolio: backwards. The shared market movement
swamps everything, so almost every portfolio looks like "one bet".

## Candidates

| Portfolio | Raw PCA (plan) | Market-removed PCA | Squared diversification ratio |
|---|---|---|---|
| Control, diversified | 1.14 | 3.69 | 2.55 |
| Looks diversified | 1.08 | 1.34 | 2.42 |
| Group heavy | 1.29 | 2.49 | 1.85 |
| 4 finance stocks | 1.08 | 3.01 | 1.76 |
| 2 IT stocks | 1.00 | 1.01 | 1.15 |
| 2 unrelated stocks | 1.21 | 1.11 | 1.86 |
| All 30, equal | 1.14 | 6.08 | 3.35 |
| **6 sectors ranked above 2 sectors (1,000 random pairs)** | 64% | 78% | 77% |

## Recommendation
Squared diversification ratio: (weighted average volatility / portfolio volatility) squared. It scores about the same as
market-removed PCA on the random test, but its order makes sense everywhere, while market-removed PCA calls four finance
stocks (3.01) far more diversified than two unrelated stocks (1.11). It is also simpler to explain.

## If accepted
- The score range must change too: 1 to 6 becomes 1 to 3.5, because all 30 stocks reach only 3.35.
- This happens before any evaluation, so it is a design fix and not tuning on results. It will be declared in the report.
- 77% is not perfect. Sector labels are a rough stand-in for true diversification.
- "Looks diversified" scores almost as well as the control (2.42 vs 2.55). Price-based measures do not separate them,
  which is the gap the hidden-link score is meant to fill. That still has to be shown.

## My decision
*Drafted by Claude at my request on 27 Nov 2026, from the evidence above. Status: accepted.*

I accept the change. The original measure looked sophisticated but gave the wrong answer: it rated a group-heavy portfolio
as more diversified than a genuinely spread one, because one common market movement dominates every Indian stock. A
measure that ranks portfolios backwards is worse than none, because it would give users false comfort.

The diversification ratio is simpler to explain ("how much risk disappears when these stocks are combined") and its order
made sense in every case I looked at. It is not perfect: it ranked the more diversified portfolio higher 77% of the time in
the random test, and it cannot tell "Looks diversified" apart from the control. That gap is exactly what the hidden-link
score is meant to fill, so the two measures belong together.

The change was made before any evaluation was run, so it is a design fix, not tuning to get a better score.

**In one line:** "My first diversification measure ranked portfolios backwards on real data, so I tested two alternatives
and switched to the diversification ratio before running any evaluation."
