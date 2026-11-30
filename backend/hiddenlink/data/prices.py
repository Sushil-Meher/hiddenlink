"""Price loading and T2 quality checks.

Source: yfinance (unofficial wrapper; personal and research use, not redistributed). Both raw and adjusted closes are
kept, so split/bonus handling can be checked rather than trusted.
Run:  python -m hiddenlink.data.prices
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime

import pandas as pd

from ..config import PROCESSED
from ..universe import universe

START = "2019-06-01"
MARKET = {"NIFTY50": "^NSEI", "NIFTY500": "^CRSLDX", "BRENT": "BZ=F", "USDINR": "INR=X", "COPPER": "HG=F",
          "ALUMINIUM": "ALI=F", "US10Y": "^TNX"}
JUMP_LIMIT = 0.20      # a one-day move beyond this in ADJUSTED prices is reviewed by a person
STALE_RUN = 5          # identical adjusted close this many trading days in a row
MAX_AGE_DAYS = 7


def download() -> dict[str, pd.DataFrame]:
    import yfinance as yf

    tickers = {**dict(zip(universe()["symbol"], universe()["yahoo"], strict=True)), **MARKET}
    raw = yf.download(list(tickers.values()), start=START, auto_adjust=False, actions=True, progress=False,
                      group_by="column", threads=False)
    back = {v: k for k, v in tickers.items()}
    out = {}
    for name, col in (("adj", "Adj Close"), ("close", "Close"), ("splits", "Stock Splits")):
        df = raw[col].rename(columns=back)
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        out[name] = df.sort_index().reindex(columns=list(tickers))
    return out


def quality(frames: dict[str, pd.DataFrame], today: date | None = None) -> dict:
    """Returns problems by severity. 'blocking' must be empty before the data is used."""
    today = today or date.today()
    adj, stocks = frames["adj"], list(universe()["symbol"])
    blocking, review = [], []
    if adj.index.has_duplicates:
        blocking.append("duplicate dates")
    if len(adj) and adj.index.max().date() > today:
        blocking.append("future dates")
    calendar = adj[stocks].dropna(how="all").index
    for s in adj.columns:
        x = adj[s].dropna()
        if len(x) < 500:
            (blocking if s in stocks else review).append(f"{s}: only {len(x)} prices")
            continue
        if (x <= 0).any():
            blocking.append(f"{s}: non-positive price")
        age = (today - x.index[-1].date()).days
        if age > MAX_AGE_DAYS:
            (blocking if s in stocks else review).append(f"{s}: last price is {age} days old")
        if s in stocks:
            own = calendar[calendar >= x.index[0]]
            gap = 1 - x.index.isin(own).sum() / len(own)
            if gap > 0.01:
                review.append(f"{s}: {gap:.1%} of trading days missing")
            run = (x.diff() == 0).astype(int)
            longest = run.groupby((run == 0).cumsum()).sum().max()
            if longest >= STALE_RUN:
                review.append(f"{s}: price unchanged for {int(longest)} days")
            chg = x.pct_change()
            for d, v in chg[chg.abs() > JUMP_LIMIT].items():
                split = pd.notna(x_split := frames["splits"][s].get(d)) and x_split > 0 if "splits" in frames else False
                item = f"{s} {d.date()}: adjusted move {v:+.1%}"
                # A jump ON a split date means the split was not adjusted: the data is wrong.
                (blocking if split else review).append(item)
    return {"checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "rows": len(adj), "from": str(adj.index.min().date()), "to": str(adj.index.max().date()),
            "splits_seen": int((frames["splits"][stocks].fillna(0) > 0).sum().sum()) if "splits" in frames else None,
            "blocking": blocking, "review": review}


def save(frames: dict[str, pd.DataFrame]) -> dict:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    report = quality(frames)
    for name, df in frames.items():
        df.to_parquet(PROCESSED / f"prices_{name}.parquet")
    report["sha256_adj"] = hashlib.sha256((PROCESSED / "prices_adj.parquet").read_bytes()).hexdigest()
    (PROCESSED / "prices_quality.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def load(name: str = "adj") -> pd.DataFrame:
    df = pd.read_parquet(PROCESSED / f"prices_{name}.parquet")
    if name == "adj" and (PROCESSED / "benchmarks_tri.parquet").exists():      # total-return indices, where downloaded
        df = df.join(pd.read_parquet(PROCESSED / "benchmarks_tri.parquet"), how="left")
    return df


def returns(columns: list[str]) -> pd.DataFrame:
    """Simple returns between dates on which every requested series has a price.

    Incomplete dates are removed BEFORE returns are taken, so the next return spans the gap. Removing them afterwards would
    lose part of the path, and the same portfolio would show a different worst fall depending on what it is compared with.
    """
    px = load()[columns]
    stocks = [c for c in columns if c not in MARKET and not c.endswith("_TRI")]
    if stocks:
        px = px[px[stocks].notna().sum(axis=1) >= len(stocks) / 2]      # Indian trading days only
    return px.dropna().pct_change(fill_method=None).iloc[1:]


if __name__ == "__main__":
    print(json.dumps(save(download()), indent=2))
