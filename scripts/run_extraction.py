"""Extract every report on disk and rebuild the stores the app reads. `--stores` only rebuilds the stores from the saved
extractions.

Every exposure that passes the evidence check goes into the store. Its size relative to revenue is kept as `materiality`
(used by the net-exposure and hidden-link numbers), not used as a gate: a printed sensitivity or a misread amount can look
small, and a gate would silently remove an exposure the evidence check accepted.

A labelled company is skipped until its label file exists, so labels are always written before the extractor runs.
"""
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink.config import PROCESSED  # noqa: E402
from hiddenlink.docs.evidence import normalise  # noqa: E402
from hiddenlink.docs.extract import extract  # noqa: E402
from hiddenlink.docs.reader import read_pdf, routed_pages  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

PDFS, OUT = ROOT / "data/raw/annual_reports/FY25", PROCESSED / "extraction"
split = json.loads((ROOT / "data/reference/split.json").read_text())
must_label = set(split["dev_labelled"] + split["test_labelled"])
OUT.mkdir(parents=True, exist_ok=True)

for s in [] if "--stores" in sys.argv else universe().index:
    pdf = PDFS / f"{s}.pdf"
    if not pdf.exists():
        continue
    if s in must_label and not (ROOT / f"data/reference/labels/{s}.json").exists():
        print(f"{s:12} waiting for its labels", flush=True)
        continue
    t = time.time()
    try:
        res = extract(pdf, s, universe().loc[s, "name"])
    except Exception as e:          # one bad report must not stop the overnight run; it is reported and stays unread
        print(f"{s:12} FAILED {type(e).__name__}: {e}", flush=True)
        continue
    (OUT / f"{s}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"{s:12} {len(res['items'])} items, {res['stats']['pages']} model pages, {time.time() - t:.0f}s", flush=True)

exposures, evidence, covered, passages = [], [], [], []
for f in sorted(OUT.glob("*.json")):
    res = json.loads(f.read_text(encoding="utf-8"))
    s, rev = res["symbol"], res["revenue"]
    covered.append(s)
    for i in res["items"]:
        size = i["amount_crore"] / rev["crore"] if i["amount_crore"] is not None and rev else None
        eid = f"{s}-{i['factor']}"
        exposures.append({"symbol": s, "type": i["type"], "factor": i["factor"], "direction": i["direction"],
                          "materiality": None if size is None else min(abs(size), 1.0), "hedged": i["hedged"], "evidence_id": eid})
        evidence.append({"id": eid, "symbol": s, "factor": i["factor"], "quote": i["quote"], "page": i["page"],
                         "document": f"{s} annual report FY2024-25", "amount": i["amount"], "unit": i["unit"],
                         "method": f"{i['grade']}:{i['method']}", "reviewed_by": ""})
    doc = read_pdf(PDFS / f"{s}.pdf", s)
    for n in routed_pages(doc, 10):
        words = normalise(doc.page(n).text).split()
        for k in range(0, max(1, len(words) - 30), 70):
            chunk = " ".join(words[k:k + 90])
            if len(re.findall(r"[a-z]{3,}", chunk.lower())) >= 15:
                passages.append({"id": f"{s}-p{n}-{k}", "symbol": s, "document": f"{s} annual report FY2024-25", "page": n, "text": chunk})
for name, data in (("exposures", exposures), ("evidence", evidence), ("covered", covered), ("passages", passages)):
    (PROCESSED / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
print(f"stores: {len(covered)} companies, {len(exposures)} exposures, {len(passages)} passages")
