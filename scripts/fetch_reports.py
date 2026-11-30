"""Download the approved reports in data/reference/report_sources.csv from the companies' own sites.

Plain requests with no browser imitation. A site that refuses is skipped and left for manual download.
"""
import csv
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/annual_reports/FY25"
LIMIT = 120 * 1024 * 1024


def fetch(client: httpx.Client, symbol: str, url: str) -> str:
    path = OUT / f"{symbol}.pdf"
    if path.exists():
        return "already here"
    part = path.with_suffix(".part")
    try:
        with client.stream("GET", url) as r:
            if r.status_code != 200:
                return f"skipped: HTTP {r.status_code}"
            size = 0
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    size += len(chunk)
                    if size > LIMIT:
                        return "skipped: larger than 120 MB"
                    f.write(chunk)
            want = r.headers.get("content-length")
            if want and "content-encoding" not in r.headers and int(want) != size:
                return f"skipped: incomplete ({size} of {want} bytes)"
        with open(part, "rb") as f:
            if f.read(5) != b"%PDF-":
                return "skipped: not a PDF"
        part.replace(path)
        return f"ok {size / 1e6:.1f} MB"
    except httpx.HTTPError as e:
        return f"skipped: {type(e).__name__}"
    finally:
        part.unlink(missing_ok=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(ROOT / "data/reference/report_sources.csv", encoding="utf-8")))
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(60, read=120)) as c:
        for r in rows:
            print(f"{r['symbol']:12}{fetch(c, r['symbol'], r['url'])}", flush=True)
            time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
