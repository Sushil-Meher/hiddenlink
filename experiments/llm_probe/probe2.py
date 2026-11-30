"""Second probe: clearer instructions + code-side evidence check, on one seen and three unseen fictional pages."""
import json, re, sys
from ollama_probe import chat, PAGE, SCHEMA

P2 = """Brightfall Airways Limited - Corporate Governance Report (page 88)
Commodity price risk and hedging activities.
Commodity | Exposure in INR (crore) | Exposure in quantity | Total % hedged
Aviation turbine fuel | 9,410 | 1,020 KT | 0
A rise in fuel prices adversely affects the Company's operating cost.
Interest rate risk: the Company has floating rate borrowings of Rs. 3,305 crore. A 100 bps increase would reduce profit by Rs. 33 crore."""
P3 = """Orvane Infotech Limited - Notes to the financial statements (page 203)
Segment information. Revenue from one customer amounted to Rs. 6,120 crore, which is 14% of total revenue.
Foreign currency risk: net USD receivables were Rs. 8,450 crore, of which 62% is hedged through forward contracts.
Appreciation of the US dollar increases the rupee value of the Company's revenue.
The Company is not exposed to commodity price risk."""
P4 = """Kestrel Foods Limited - Report of the Directors (page 41)
The Company opened four new plants and launched 12 products. Employee strength rose to 8,410.
Risk management is overseen by a Board committee which met four times. Further details are in the annual report."""

# (type, factor keyword, amount, hedged, effect or None if either acceptable)
GOLD = {
 "P1 seen": (PAGE, [("commodity", "titanium", 1120, {0}, None), ("commodity", "crude", 722, {18}, "hurts"), ("currency", "", 214, {0, None}, None)]),
 "P2 new": (P2, [("commodity", "fuel", 9410, {0}, "hurts"), ("interest_rate", "", 3305, {None, 0}, "hurts")]),
 "P3 new": (P3, [("customer", "", 6120, {None}, None), ("currency", "", 8450, {62}, "helps")]),
 "P4 new": (P4, []),
}
PROMPT = """Extract every material risk exposure stated on the page. Rules:
- type: commodity, currency, interest_rate, customer (one customer is a large share of revenue), group.
- One entry per risk factor. Do not create a separate entry for a sentence that only explains an entry; use it for effect_if_factor_rises.
- effect_if_factor_rises: read the WHOLE page. If any sentence says a rise in this factor raises cost, reduces profit or is adverse -> hurts. If it raises revenue or profit -> helps. Otherwise not_stated.
- amount_crore / hedged_pct: the stated number, or null if that number is not stated.
- quote: copy the ONE line that contains this entry's amount, exactly.
- If the page states no exposure, return an empty list. Never list something the page says is not an exposure.

PAGE:
"""
def digits(x): return re.sub(r"[^\d.]", "", x)
def supported(e, page):
    """Deterministic evidence check: verbatim AND contains the claimed amount."""
    q = e["quote"].strip()
    if not q or q not in page: return False
    if e["amount_crore"] is None: return True
    want = f"{e['amount_crore']:g}"
    return want in [digits(t) for t in re.findall(r"[\d,]+\.?\d*", q)]

for m in sys.argv[1:]:
    chat(m, [{"role": "user", "content": "hi"}])
    hit = tot = extra = fld = fldtot = sup = n = 0; secs = []
    for name, (page, gold) in GOLD.items():
        d, s = chat(m, [{"role": "user", "content": PROMPT + page}], format=SCHEMA); secs.append(s)
        try: out = json.loads(d["message"]["content"])["exposures"]
        except Exception as ex: print(name, "BAD JSON", d.get("done_reason")); out = []
        used = set()
        for t, k, amt, hed, eff in gold:
            tot += 1
            i = next((i for i, e in enumerate(out) if i not in used and e["type"] == t and k in e["factor"].lower()), None)
            if i is None: print("  ", name, "MISSED", t, k); continue
            used.add(i); hit += 1; e = out[i]
            for lab, good in (("amount", e["amount_crore"] == amt), ("hedge", e["hedged_pct"] in hed),
                              ("effect", eff is None or e["effect_if_factor_rises"] == eff)):
                fldtot += 1; fld += good
                if not good: print("  ", name, t, "wrong", lab, {"amount": e["amount_crore"], "hedge": e["hedged_pct"], "effect": e["effect_if_factor_rises"]}[lab])
        ex = [e for i, e in enumerate(out) if i not in used]; extra += len(ex)
        for e in ex: print("  ", name, "EXTRA", e["type"], e["factor"], e["amount_crore"], "| kept by evidence check:", supported(e, page))
        for e in out: n += 1; sup += supported(e, page)
    print(f"{m}: found {hit}/{tot}, extra {extra}, fields right {fld}/{fldtot}, quote supports amount {sup}/{n}, avg {sum(secs)/len(secs):.1f}s/page")
