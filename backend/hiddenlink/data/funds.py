"""Mutual-fund portfolios from the fund houses' monthly disclosures, and NAVs from AMFI.

Files are untrusted data: read with openpyxl (no macros run), values only. Every holding is checked by ISIN check digit, and
the fund's equity total must not exceed 100%. Anything that is not equity (debt, money market, cash) is grouped as cash.
Run:  python -m hiddenlink.data.funds
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import openpyxl

from ..config import PROCESSED, RAW
from ..universe import isin_is_valid, universe

FUNDS = RAW / "funds"
# code: (file, sheet, AMFI scheme name, category)
CHOSEN = {
    "PPLCF": ("PPFAS_PPLCF_2026-10-31.xlsx", "PPLCF", "Parag Parikh Large Cap Fund", "Large cap"),
    "NIPLC": ("NIPPON_ALL_2026-10-31.xls", "EA", "Nippon India Large Cap Fund", "Large cap"),
    "PPFCF": ("PPFAS_PPFCF_2026-10-31.xlsx", "PPFCF", "Parag Parikh Flexi Cap Fund", "Flexi cap"),
    "NIFLX": ("NIPPON_ALL_2026-10-31.xls", "LC", "Nippon India Flexi Cap Fund", "Flexi cap"),
    "NIMID": ("NIPPON_ALL_2026-10-31.xls", "GF", "Nippon India Growth Mid Cap Fund", "Mid cap"),
    "NIPHA": ("NIPPON_ALL_2026-10-31.xls", "PH", "Nippon India Pharma Fund", "Sector: pharma"),
    "NIN50": ("NIPPON_ALL_2026-10-31.xls", "NF", "Nippon India Index Fund - Nifty 50 Plan", "Index: Nifty 50"),
    "NI5EW": ("NIPPON_ALL_2026-10-31.xls", "EW", "Nippon India Nifty 500 Equal Weight Index Fund", "Index: Nifty 500 equal weight"),
}
AS_OF = "2026-10-31"

# Fund files use AMFI industry names; the app uses broader sectors. Unlisted names are kept as printed.
SECTOR = [(r"bank|financ|capital market|insurance", "Financial Services"), (r"it - |software|it services", "Information Technology"),
          (r"pharma|healthcare|biotech", "Healthcare"), (r"^automobiles", "Automobile"), (r"auto components", "Auto Components"),
          (r"petroleum|^oil|^gas", "Oil and Gas"), (r"^power", "Power"), (r"^construction$", "Construction"),
          (r"cement", "Construction Materials"), (r"fmcg|food|personal products|beverages|agricultural food", "FMCG"),
          (r"consumer durables", "Consumer Durables"), (r"chemical|fertili|agrochem", "Chemicals"),
          (r"ferrous|metal|mining|consumable fuels", "Metals and Mining"), (r"telecom", "Telecommunication"),
          (r"transport|leisure", "Services"), (r"realty", "Realty"), (r"retail", "Consumer Services"),
          (r"industrial|electrical equipment|aerospace|defen", "Capital Goods")]


def sector(industry: str, isin: str = "IN") -> str:
    if not isin.startswith("IN"):
        return "Foreign equity"
    low = (industry or "").strip().lower()
    return next((s for pat, s in SECTOR if re.search(pat, low)), (industry or "Unknown").strip())


def _num(x) -> float | None:
    if isinstance(x, int | float):
        return float(x)
    m = re.search(r"-?\d[\d,]*\.?\d*", str(x or ""))
    return float(m.group().replace(",", "")) if m else None


def parse_sheet(rows: list[tuple]) -> dict:
    """Equity holdings between 'Equity & Equity related' and the first 'Total' row, as fractions of net assets."""
    head = next((i for i, r in enumerate(rows) if any(str(c).strip().upper() == "ISIN" for c in r if c)
                 and any(re.match(r"%\s*to", str(c or ""), re.I) for c in r)), None)
    if head is None:
        raise ValueError("no header row with ISIN and % to net assets")
    h = [str(c or "").strip().lower() for c in rows[head]]
    col = {"isin": h.index("isin"), "name": next(i for i, c in enumerate(h) if c.startswith("name of")),
           "industry": next(i for i, c in enumerate(h) if c.startswith("industry")),
           "pct": next(i for i, c in enumerate(h) if re.match(r"%\s*to", c))}
    out, names, inds, arb = {}, {}, {}, 0.0
    started = hedged = False
    for r in rows[head + 1:]:
        first = next((str(c).strip() for c in r if c not in (None, "")), "")
        low = first.lower()
        if re.match(r"equity\s*&\s*equity", low):              # domestic, and again for the foreign section
            started, hedged = True, False
            continue
        if started and low == "total":
            started = False
            continue
        if started and re.match(r"arbitrage", low):            # stock held against a futures sale: behaves like cash
            hedged = True
            continue
        if started and re.match(r"\([a-z]\)", low):
            hedged = False
        isin = str(r[col["isin"]] or "").strip().upper() if col["isin"] < len(r) else ""
        if not started or not isin_is_valid(isin):
            continue
        pct = _num(r[col["pct"]])
        if pct is None or pct < 0:
            continue
        if hedged:
            arb += pct
            continue
        out[isin] = out.get(isin, 0.0) + pct
        names[isin] = str(r[col["name"]] or "").strip()
        inds[isin] = str(r[col["industry"]] or "").strip()
    if not out:
        raise ValueError("no equity holdings found")
    if sum(out.values()) + arb > 1.5:                 # printed as percentages, not fractions
        out, arb = {k: v / 100 for k, v in out.items()}, arb / 100
    total = sum(out.values())
    if total > 1.0 + 1e-3:
        raise ValueError(f"equity adds up to {total:.4f} of net assets")
    return {"weights": out, "names": names, "industries": inds, "equity": total, "arbitrage": arb}


def navs(path: Path) -> dict[str, tuple[float, str, str]]:
    """AMFI NAVAll.txt: scheme name (Direct plan, growth) -> (nav, date, scheme code)."""
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        p = line.split(";")
        if len(p) == 8 and p[4].strip() == "Direct Plan" and p[5].strip().lower().startswith("growth") and (v := _num(p[6])):
            out[p[3].strip().lower()] = (v, p[7].strip(), p[0].strip())
    return out


def build() -> dict:
    u = universe()
    by_isin = dict(zip(u["isin"], u.index, strict=True))
    nav_file = FUNDS / "AMFI_NAVAll_latest.txt"
    nav = navs(nav_file)
    funds, seen_names, problems = {}, {}, []
    books: dict[str, list] = {}
    for code, (file, sheet, scheme, category) in CHOSEN.items():
        path = FUNDS / file
        if path not in books:
            with open(path, "rb") as fh:          # the .xls name is a mislabelled .xlsx; open by content, not extension
                wb = openpyxl.load_workbook(fh, read_only=True, data_only=True)
                books[path] = [(s, list(wb[s].iter_rows(values_only=True))) for s in wb.sheetnames]
        rows = dict(books[path])[sheet]
        p = parse_sheet(rows)
        n = nav.get(scheme.lower())
        if n is None:
            problems.append(f"{code}: no AMFI NAV for {scheme}")
        hold = {by_isin.get(i, i): w for i, w in p["weights"].items()}
        hold["CASH"] = round(max(0.0, 1.0 - p["equity"]), 6)
        secs = {by_isin.get(i, i): sector(p["industries"][i], i) for i in p["weights"]}
        for i, name in p["names"].items():
            seen_names[i] = name
        funds[code] = {"name": scheme, "category": category, "as_of": AS_OF, "nav": n[0] if n else None,
                       "nav_date": n[1] if n else None, "amfi_code": n[2] if n else None, "holdings": hold,
                       "sectors": {k: v for k, v in secs.items() if k not in u.index},
                       "names": {by_isin.get(i, i): nm for i, nm in p["names"].items() if i not in by_isin},
                       "arbitrage": round(p["arbitrage"], 6), "source": file, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    # Cross-check our own company list: a covered company held under a different ISIN means our ISIN is wrong.
    for s, r in u.iterrows():
        key = r["name"].lower().split()[0]
        clash = [i for i, nm in seen_names.items() if nm.lower().startswith(key) and i != r["isin"] and i.startswith("INE")
                 and re.search(r"\b" + re.escape(r["name"].lower().split()[0]), nm.lower())]
        held = r["isin"] in seen_names
        if not held and clash:
            problems.append(f"{s}: our ISIN {r['isin']} not seen; funds hold {clash[:2]} named {[seen_names[c] for c in clash[:2]]}")
    confirmed = sorted(s for s, r in u.iterrows() if r["isin"] in seen_names)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "funds.json").write_text(json.dumps(funds, indent=1), encoding="utf-8")
    return {"funds": {k: {"holdings": len(v["holdings"]) - 1, "equity": round(1 - v["holdings"]["CASH"], 4), "nav": v["nav"],
                          "in_our_30": round(sum(w for s, w in v["holdings"].items() if s in u.index), 4)} for k, v in funds.items()},
            "isins_confirmed_by_funds": f"{len(confirmed)} of {len(u)}", "not_held_by_any_fund": sorted(set(u.index) - set(confirmed)),
            "problems": problems}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
