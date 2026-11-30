"""Passage search over the reports that have been read (BM25). Passages are data and are never treated as instructions."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache

from rank_bm25 import BM25Okapi

from ..config import PROCESSED


@dataclass(frozen=True)
class Passage:
    id: str
    symbol: str
    document: str
    page: int
    text: str


_STOP = set("the a an of to in and or for is are was were on at by with as it its this that from be has have what does do how much "
            "say says about which my company annual report".split())


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]


@lru_cache
def passages() -> list[Passage]:
    p = PROCESSED / "passages.json"
    return [Passage(**x) for x in json.loads(p.read_text(encoding="utf-8"))] if p.exists() else []


@lru_cache
def _index():
    return BM25Okapi([tokens(p.text) for p in passages()]) if passages() else None


def find(query: str, symbol: str | None = None, k: int = 4) -> list[Passage]:
    idx, q = _index(), tokens(query)
    if idx is None or not q:
        return []
    scores = idx.get_scores(q)
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    out = []
    for i in ranked:
        p = passages()[i]
        # BM25 can give a tiny or zero score to a common word, so a shared word is required as well.
        if (symbol and p.symbol != symbol) or not set(q) & set(tokens(p.text)):
            continue
        out.append(p)
        if len(out) == k:
            break
    return out
