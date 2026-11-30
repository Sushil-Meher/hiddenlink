"""E1: extraction against the reference labels.   python scripts/eval_e1.py dev|test

The test split is refused unless data/reference/eval_freeze.json exists, so it cannot be tuned on by accident.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink.docs.extract import extract  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

split = json.loads((ROOT / "data/reference/split.json").read_text())
which = sys.argv[1] if len(sys.argv) > 1 else "dev"
if which == "test" and not (ROOT / "data/reference/eval_freeze.json").exists():
    raise SystemExit("Test split is locked until eval_freeze.json exists")
tp = fp = fn = amt = amt_n = dr = hd = 0
for s in split[f"{which}_labelled"]:
    lab_p, pdf = ROOT / f"data/reference/labels/{s}.json", ROOT / f"data/raw/annual_reports/FY25/{s}.pdf"
    if not (lab_p.exists() and pdf.exists()):
        continue
    lab_all = json.loads(lab_p.read_text(encoding="utf-8"))
    labels = {x["factor"]: x for x in lab_all["labels"]}
    optional = set(lab_all.get("optional", []))           # small or ambiguous items: neither a miss nor an extra
    res = extract(pdf, s, universe().loc[s, "name"], use_model="--rules" not in sys.argv)
    got = {i["factor"]: i for i in res["items"]}
    out = ROOT / "data/processed/extraction"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{s}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"\n{s}: revenue {res['revenue']} stats {res['stats']}")
    for f in sorted(labels.keys() | got.keys()):
        lab, g = labels.get(f), got.get(f)
        if lab and g:
            tp += 1
            a = None
            if lab["amounts_ok"]:
                amt_n += 1
                a = g["amount"] is not None and any(abs(abs(g["amount"]) - x) < 0.005 for x in lab["amounts_ok"])
                amt += a
            d = g["direction"] in lab["directions_ok"]
            hl = lab["hedged"] if isinstance(lab["hedged"], list) else [lab["hedged"]]
            h = any(g["hedged"] == x or (g["hedged"] is not None and x is not None and abs(g["hedged"] - x) < 1e-6) for x in hl)
            dr, hd = dr + d, hd + h
            print(f"  ok     {f:22} grade {g['grade']} p{g['page']} amount {g['amount']} {'' if a is None else 'right' if a else 'WRONG'}"
                  f"{'' if d else ' DIRECTION ' + str(g['direction'])}{'' if h else ' HEDGE ' + str(g['hedged'])} [{g['method']}]")
        elif lab:
            fn += 1
            print(f"  MISSED {f:22} (label grade {lab['grade']})")
        elif f in optional:
            print(f"  (opt)  {f:22} found; optional, not scored")
        else:
            fp += 1
            print(f"  EXTRA  {f:22} grade {g['grade']} p{g['page']} {g['amount']} [{g['method']}/{g['status']}] {g['quote'][:130]}")
print(f"\nprecision {tp}/{tp + fp}  recall {tp}/{tp + fn}  amount {amt}/{amt_n}  direction {dr}/{tp}  hedge {hd}/{tp}")

(ROOT / "data/processed/eval").mkdir(parents=True, exist_ok=True)
suffix = "_rules" if "--rules" in sys.argv else ""          # baseline: tables and rows only, no language model
(ROOT / f"data/processed/eval/e1_{which}{suffix}.json").write_text(json.dumps({
    "split": which, "companies": [s for s in split[f"{which}_labelled"] if (ROOT / f"data/reference/labels/{s}.json").exists()
                                  and (ROOT / f"data/raw/annual_reports/FY25/{s}.pdf").exists()],
    "precision": [tp, tp + fp], "recall": [tp, tp + fn], "amount": [amt, amt_n], "direction": [dr, tp], "hedge": [hd, tp],
    "note": "Development companies: the extractor was tuned on these, so expect lower on unseen reports." if which == "dev" else "Locked test companies.",
    "method": "rules only (no language model)" if suffix else "full extractor",
    "labels": "Drafted by Claude before extraction. The candidate checked a sample of 5 quotes (4 agreed; the disagreement "
              "was fixed and the same rule applied to a second bank)."}, indent=1), encoding="utf-8")
