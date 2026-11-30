"""Read-only reference stores (evidence, funds) and the in-memory portfolio store."""
from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache

from .config import PROCESSED
from .engine.exposure import Exposure
from .engine.portfolio import Holding


@dataclass(frozen=True)
class Evidence:
    id: str
    symbol: str
    factor: str
    quote: str
    page: int
    document: str
    amount: float | None = None
    unit: str | None = None
    method: str = "rule"             # rule | model
    reviewed_by: str = ""            # empty means no person has checked it


def _read(name: str) -> list | dict:
    p = PROCESSED / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@lru_cache
def exposures() -> list[Exposure]:
    return [Exposure(**e) for e in _read("exposures.json")]


@lru_cache
def evidence() -> dict[str, Evidence]:
    return {e["id"]: Evidence(**e) for e in _read("evidence.json")}


@lru_cache
def covered() -> set[str]:
    """Companies whose report has been read, including those where nothing material was found."""
    return set(_read("covered.json"))


@lru_cache
def funds() -> dict[str, dict]:
    """code -> {name, as_of, nav, holdings: {symbol or ISIN: fraction}, sectors: {id: sector}}"""
    return dict(_read("funds.json") or {})


@dataclass
class Session:
    owner: str
    holdings: list[Holding]
    created: float = field(default_factory=time.monotonic)


class PortfolioStore:
    """Portfolios live in memory only, expire, and are visible only to the key that created them."""

    def __init__(self, ttl: float = 6 * 3600, limit: int = 500):
        self._d: dict[str, Session] = {}
        self._lock, self._ttl, self._limit = threading.Lock(), ttl, limit

    def add(self, owner: str, holdings: list[Holding]) -> str:
        with self._lock:
            now = time.monotonic()
            self._d = {k: v for k, v in self._d.items() if now - v.created < self._ttl}
            if len(self._d) >= self._limit:
                self._d.pop(min(self._d, key=lambda k: self._d[k].created))
            pid = secrets.token_urlsafe(16)
            self._d[pid] = Session(owner, holdings)
            return pid

    def get(self, owner: str, pid: str) -> list[Holding] | None:
        with self._lock:
            s = self._d.get(pid)
            if s is None or s.owner != owner or time.monotonic() - s.created >= self._ttl:
                return None          # the same answer for 'not yours' and 'does not exist'
            return s.holdings

    def delete(self, owner: str, pid: str) -> bool:
        with self._lock:
            s = self._d.get(pid)
            if s is None or s.owner != owner:
                return False
            del self._d[pid]
            return True
