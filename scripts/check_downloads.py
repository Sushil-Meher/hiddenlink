"""Check the hand-downloaded files and record where they came from (data/manifest.csv).

Run:  .venv\\Scripts\\python scripts\\check_downloads.py
"""
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from hiddenlink.docs.evidence import normalise  # noqa: E402
from hiddenlink.docs.reader import SIGNALS, find_pages, read_pdf  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

REPORTS = ROOT / "data" / "raw" / "annual_reports" / "FY25"
KEYWORD = {"INDIGO": "interglobe", "M&M": "mahindra", "LT": "larsen", "TCS": "tata consultancy", "BPCL": "bharat petroleum",
           "ONGC": "oil and natural gas", "SBIN": "state bank of india", "ADANIPORTS": "adani ports", "MRF": "mrf",
           "DRREDDY": "reddy", "BAJAJ-AUTO": "bajaj auto", "ULTRACEMCO": "ultratech", "ITC": "itc", "NTPC": "ntpc"}


def check(symbol: str, name: str) -> dict:
    path = REPORTS / f"{symbol}.pdf"
    row = {"symbol": symbol, "file": path.name, "status": "missing", "problem": "", "pages": "", "mb": "",
           "sha256": "", "checked_at": datetime.now().isoformat(timespec="seconds")}
    if not path.exists():
        return row
    row["mb"] = round(path.stat().st_size / 1e6, 1)
    if path.read_bytes()[:5] != b"%PDF-":
        return row | {"status": "wrong", "problem": "not a PDF (maybe a web page was saved)"}
    try:
        doc = read_pdf(path, symbol)
    except Exception as e:  # damaged or protected file: report it and carry on with the rest
        return row | {"status": "wrong", "problem": str(e)[:80]}
    row |= {"pages": len(doc.pages), "sha256": doc.sha256}
    text = normalise(" ".join(p.text for p in doc.pages)).lower()
    problems = []
    if len(text) < 1000 * len(doc.pages) * 0.3:
        problems.append("little text: may be scanned images")
    if KEYWORD.get(symbol, name.split()[0].lower()) not in text:
        problems.append("company name not found")
    old, new = len(re.findall(r"2024-(?:20)?25", text)), len(re.findall(r"2025-(?:20)?26", text))
    if old == 0 or new > old:
        problems.append(f"may be the wrong year (2024-25 seen {old}x, 2025-26 seen {new}x)")
    if len(doc.pages) < 80:
        problems.append("short: may be only part of the report")
    hits = {k: len(find_pages(doc, k)) for k in SIGNALS}
    row["found"] = " ".join(f"{k}:{n}" for k, n in hits.items())
    return row | {"status": "check" if problems else "ok", "problem": "; ".join(problems)}


def main() -> None:
    rows = [check(r.symbol, r["name"]) for _, r in universe().iterrows()]
    fields = ["symbol", "file", "status", "problem", "pages", "mb", "found", "sha256", "checked_at"]
    with open(ROOT / "data" / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields, restval="")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        if r["status"] != "missing":
            print(f"{r['status']:8}{r['symbol']:12}{r['pages']:>5} pages  {r.get('found', '')}  {r['problem']}")
    missing = [r["symbol"] for r in rows if r["status"] == "missing"]
    print(f"\n{sum(r['status'] == 'ok' for r in rows)} ok, {sum(r['status'] in ('check', 'wrong') for r in rows)} to look at, "
          f"{len(missing)} missing")
    if missing:
        print("Missing:", ", ".join(missing))


if __name__ == "__main__":
    main()
