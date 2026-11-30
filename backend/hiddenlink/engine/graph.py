"""Exposure graph: company -> factor -> parent factor. Every company edge carries evidence.

An edge through a parent (for example jet fuel -> crude oil) is our own domain rule. It is marked 'derived' everywhere so
it is never presented as something the company said.
"""
from __future__ import annotations

from dataclasses import replace

import networkx as nx

from ..docs.evidence import factors
from .exposure import Exposure


def with_derived(exposures: list[Exposure]) -> list[Exposure]:
    """Add one parent exposure per disclosed child. The amount, hedge and direction are not carried over for net figures:
    a hedge on jet fuel is not a hedge on crude, so only breadth is inherited."""
    have = {(e.symbol, e.factor) for e in exposures}
    out = list(exposures)
    for e in exposures:
        parent = factors().get(e.factor, {}).get("parent")
        if parent and (e.symbol, parent) not in have:
            out.append(replace(e, factor=parent, direction=None, materiality=None, hedged=None))
            have.add((e.symbol, parent))
    return out


def build(exposures: list[Exposure]) -> nx.DiGraph:
    g = nx.DiGraph()
    for e in exposures:
        f = factors().get(e.factor, {})
        g.add_node(e.symbol, kind="company")
        g.add_node(e.factor, kind="factor", label=f.get("label", e.factor), type=e.type)
        if g.has_edge(e.symbol, e.factor):
            g[e.symbol][e.factor]["evidence"].append(e.evidence_id)
        else:
            g.add_edge(e.symbol, e.factor, derived=False, evidence=[e.evidence_id], direction=e.direction, hedged=e.hedged)
        if parent := f.get("parent"):
            p = factors()[parent]
            g.add_node(parent, kind="factor", label=p["label"], type=p["type"])
            g.add_edge(e.factor, parent, derived=True, evidence=[])
    return g


def trace(g: nx.DiGraph, symbol: str, factor: str) -> list[dict]:
    """The steps that connect a company to a factor, or an empty list when there is no connection."""
    if symbol not in g or factor not in g or not nx.has_path(g, symbol, factor):
        return []
    path = nx.shortest_path(g, symbol, factor)
    return [{"from": a, "to": b, "derived": g[a][b]["derived"], "evidence": list(g[a][b]["evidence"])}
            for a, b in zip(path, path[1:], strict=False)]


def shared(g: nx.DiGraph, symbols: list[str]) -> dict[str, list[str]]:
    """factor -> held companies connected to it, directly or through a parent, for factors reached by two or more."""
    reach: dict[str, list[str]] = {}
    for s in sorted(set(symbols)):
        if s in g:
            for f in nx.descendants(g, s):
                reach.setdefault(f, []).append(s)
    return {f: v for f, v in sorted(reach.items()) if len(v) >= 2}
