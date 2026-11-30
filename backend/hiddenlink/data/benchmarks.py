"""Nifty total-return indices (dividends reinvested) from niftyindices.com, downloaded by hand one year at a time.

Run:  python -m hiddenlink.data.benchmarks
"""
from __future__ import annotations

import json

import pandas as pd

from ..config import PROCESSED, RAW

FILES = {"NIFTY50_TRI": "NIFTY50_TRI_*.csv", "NIFTY500_TRI": "NIFTY500_TRI_*.csv"}


def read(pattern: str) -> pd.Series:
    parts = []
    for f in sorted((RAW / "benchmarks").glob(pattern)):
        df = pd.read_csv(f)
        col = next(c for c in df.columns if "total returns index" in c.lower())
        s = pd.Series(pd.to_numeric(df[col].astype(str).str.replace(",", ""), errors="coerce").to_numpy(),
                      index=pd.to_datetime(df["Date"], format="%d %b %Y"))
        parts.append(s)
    if not parts:
        return pd.Series(dtype=float)
    s = pd.concat(parts).sort_index()
    return s[~s.index.duplicated(keep="last")].dropna()


def build() -> dict:
    out = pd.DataFrame({k: read(v) for k, v in FILES.items()}).sort_index()
    report = {"rows": len(out), "from": str(out.index.min().date()) if len(out) else None,
              "to": str(out.index.max().date()) if len(out) else None, "problems": []}
    for c in out.columns:
        s = out[c].dropna()
        gaps = s.index.to_series().diff().dt.days
        if (gaps > 7).any():
            report["problems"].append(f"{c}: {int((gaps > 7).sum())} gaps longer than a week")
        if (s.pct_change().abs() > 0.15).any():
            report["problems"].append(f"{c}: a one-day move above 15%")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out.to_parquet(PROCESSED / "benchmarks_tri.parquet")
    return report


def load() -> pd.DataFrame:
    p = PROCESSED / "benchmarks_tri.parquet"
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
