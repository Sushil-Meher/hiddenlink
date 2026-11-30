"""Claim verifier. Runs on every answer, after the model and before the user. No model is involved.

A sentence passes only if: it cites facts that exist; every number in it appears in those facts; every covered company it
names appears in those facts; its direction words agree; and it contains no advice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..docs.evidence import normalise
from ..universe import universe

ADVICE = re.compile(
    r"\b(?:you|one|investors?)\s+(?:should|must|ought to|may want to|might want to|could consider|need to)\b"
    r"|\b(?:i|we)\s+(?:recommend|suggest|advise)\b|\b(?:recommend(?:ed|ation)?|advisable)\b"
    r"|\b(?:consider|try)\s+(?:buying|selling|reducing|adding|switching|exiting|holding|diversifying|trimming|rebalancing)\b"
    r"|\b(?:good|great|right|best)\s+time\s+to\b|\b(?:buy|sell|exit|hold|trim|accumulate)\s+(?:this|these|it|the|your|more|now)\b"
    r"|\b(?:will|is going to)\s+(?:rise|fall|crash|go up|go down|outperform|recover)\b", re.I)
_NUM = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")
_RISE = re.compile(r"\b(?:gains?|benefits?|helps?|helped|profits? from)\b", re.I)
_FALL = re.compile(r"\b(?:hurts?|loses?|losses?|harms?|costs? more|increase[sd]? (?:raw material )?costs?)\b", re.I)


@dataclass(frozen=True)
class Result:
    ok: bool
    problems: tuple[str, ...]


def numbers(text: str) -> set[float]:
    """Absolute values, so 'fell 24.6%' can cite '-24.6%'. Digits inside identifiers such as F12 or FY25 are ignored."""
    return {abs(float(m.group().replace(",", ""))) for m in _NUM.finditer(normalise(text))}


def companies(text: str) -> set[str]:
    """Covered companies named in the text, by name or by upper-case symbol."""
    low, out = normalise(text).lower(), set()
    for s, r in universe().iterrows():
        short = re.sub(r"\s+(?:industries|india|limited|corporation|laboratories|bank)$", "", r["name"].lower())
        # a short name such as 'HDFC' or 'State' would be ambiguous, so banks keep their full name
        name = r["name"].lower() if r["name"].lower().endswith("bank") or len(short) < 4 else short
        if re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", low) or re.search(rf"(?<![A-Za-z0-9&-]){re.escape(s)}(?![A-Za-z0-9&-])", text):
            out.add(s)
    return out


def sentence(text: str, cited: list[str], facts: dict[str, str]) -> Result:
    p = []
    if ADVICE.search(text):
        p.append("contains advice or a prediction")
    unknown = [c for c in cited if c not in facts]
    if unknown:
        p.append(f"cites facts that do not exist: {', '.join(unknown)[:60]}")
    if not cited:
        p.append("cites no fact")
    src = " ".join(facts[c] for c in cited if c in facts)
    if extra := sorted(numbers(text) - numbers(src)):
        p.append(f"numbers not in the cited facts: {', '.join(f'{x:g}' for x in extra)}")
    if extra := sorted(companies(text) - companies(src)):
        p.append(f"companies not in the cited facts: {', '.join(extra)}")
    if _RISE.search(text) and not _FALL.search(text) and _FALL.search(src) and not _RISE.search(src):
        p.append("direction contradicts the cited facts")
    if _FALL.search(text) and not _RISE.search(text) and _RISE.search(src) and not _FALL.search(src):
        p.append("direction contradicts the cited facts")
    return Result(not p, tuple(p))
