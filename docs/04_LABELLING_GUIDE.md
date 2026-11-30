# Labelling guide

Labels are drafted by Claude from the PDF before the extractor runs on that company, then a random 20% is checked by me.

**Pages read:** found from the contents list and a plain phrase search (not the product's page finder): corporate
governance commodity section and the page after it, risk sections of the MD&A, consolidated profit and loss,
consolidated market-risk note, segment note.

**What counts as one label:** one company + one factor. Use consolidated figures; use standalone only if there are none.

| Field | Rule |
|---|---|
| `grade` | `A` disclosed exposure table or market-risk figure; `B` cost line in the profit and loss; `C` words only |
| `directions_ok` | Effect on the company when the factor rises: +1 gains, -1 loses, null not stated. A list when the text is open to more than one reading. "Currency rises" means it strengthens against the rupee |
| `amounts_ok` | Numbers as printed that fairly state the exposure (balance, net balance or sensitivity). Empty for grade C |
| `hedged` | 0 to 1 if printed, else null. "Nil" in the hedge column is 0. "We hedge a portion" is null |
| `pages_ok` | PDF page numbers (viewer position) where it can be found |
| `material` | Not labelled by hand: amount / consolidated revenue >= 2%, computed by code. Grade C is "stated", with no size |

**Not a label:** past price commentary with no link to the company's results; policy statements with no factor;
currencies lumped into "Others"; anything the company says it is *not* exposed to (recorded as a negative instead).

**Optional items:** a currency or factor that is printed but small (well under 1% of revenue) or too vague to call either
way is listed under `optional`. Finding it is not an error and missing it is not a miss.

**Negatives:** statements that something is *not* an exposure ("Not Applicable", "Nil", "no single customer is 10%")
are recorded with their quote. Two companies so far state Nil or Not Applicable for commodities while naming commodity
risks elsewhere in the same report; both statements are kept.

**Banks and lenders:** interest-rate and currency figures for banks are published in Basel III Pillar 3 disclosures,
not the annual report, so bank labels are mostly grade C.

**Rule from the person check (27 Nov 2026):** a sentence that only says a risk is *managed* (for example "management of interest rate risk in the banking book") is not evidence of an exposure. It is optional, not a label. Applied to HDFC Bank (checked) and ICICI Bank (same wording).
