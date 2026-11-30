"""Company master data and ISIN validation."""
from functools import lru_cache

import pandas as pd

from .config import REFERENCE


def isin_is_valid(isin: str) -> bool:
    """ISO 6166 check digit (Luhn over letters expanded to numbers)."""
    if not isinstance(isin, str) or len(isin) != 12 or not (isin.isascii() and isin.isalnum()):
        return False
    if isin != isin.upper() or not isin[:2].isalpha() or not isin[-1].isdigit():
        return False
    digits = "".join(str(int(c, 36)) for c in isin)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n // 10 + n % 10
    return total % 10 == 0


@lru_cache
def universe() -> pd.DataFrame:
    df = pd.read_csv(REFERENCE / "universe.csv", dtype=str).fillna({"group": ""})
    bad = df.loc[~df["isin"].map(isin_is_valid), "symbol"].tolist()
    if bad:
        raise ValueError(f"Invalid ISIN check digit: {bad}")
    if df["isin"].duplicated().any() or df["symbol"].duplicated().any():
        raise ValueError("Duplicate symbol or ISIN in universe")
    return df.set_index("symbol", drop=False)
