# Decision 003: who writes the reference labels and questions

Status: applied on 26 Nov 2026 at my request, because of the two-day deadline.

## Change
Before: I label 13 companies and write 160 questions by hand (10+ hours). Now: **Claude drafts both; I check a sample.**

## Why this is still a fair test
- The product runs on `qwen3:8b` and `gpt-oss-120b`. Claude is a different model and is not part of the product, so the
  product is not marking its own work.
- Labels are written from the PDF before the extractor is run on that company, and saved with a timestamp.
- Numeric answers come from code, and multi-step answers from the reference graph. Neither is a model's opinion.

## What is weaker
- Two models can share the same mistake, and Claude also wrote the extractor. Only my sample can catch that.
- A score against these labels means "agrees with Claude's reading, which I checked on N items", not "is true".

## What I must do (about 3 hours in total)
| Task | Amount | Time |
|---|---|---|
| Check labels against the PDF, blind | random 20% | 1.5 h |
| Check questions are clear and answers right | 30 of 160 | 45 min |
| Grade answers blind | 30 | 45 min |

The report states who wrote what and the agreement rate. If I check nothing, it says "not verified by a person".
Never write "hand-labelled by me": it would be untrue, and an interviewer will ask how I labelled an item.

## My decision
*Drafted by Claude at my request on 27 Nov 2026, from the evidence above. Status: accepted.*

With a two-day deadline I could not hand-label 13 annual reports, so Claude drafted the reference labels and I checked a
random sample. I still consider the test fair: Claude is not part of the product, labels were written before the extractor
ran on each company, and numbers come from code rather than a model's opinion.

My check covered 5 of 25 labels and I agreed with 4. The one I rejected was an HDFC Bank sentence that only said the bank
manages interest rate risk; it did not show that profit or value changes with rates. I removed it from scoring and applied
the same rule to an identical ICICI Bank sentence. That shows the check had a real effect on the answer key.

With more time I would check more labels myself, ask a second person to label a few independently, and report how often
we agree.

**In one line:** "An AI drafted the answer key; I checked a random 20%, agreed with 4 of 5, and where I disagreed I changed
the rule and took those items out of the scoring."
