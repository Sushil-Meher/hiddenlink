"""E2: answer quality across ablation arms. Resumable: every answer is saved as it is produced, so a restart continues.

  python scripts/eval_e2.py test [--provider ollama] [--limit N]

Arms (same model, same questions):
  A0  model alone, given the holdings list, no tools
  A1  Python risk tools only (no report search, no exposure graph)
  A3  risk tools + report search (no exposure graph)
  A4  all tools including the exposure graph, answer BEFORE the verifier (the first draft)
  A5  the full system: all tools + verifier (A4 and A5 come from the same run)
"""
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink import llm  # noqa: E402
from hiddenlink.agent import agent, verify  # noqa: E402
from hiddenlink.docs.evidence import numbers_in  # noqa: E402
from hiddenlink.engine.portfolio import parse_csv  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

RISK = {"get_portfolio", "get_risk_metrics", "get_benchmark_comparison", "get_fund_overlap", "run_stress_test"}
ARMS = {"A1": RISK, "A3": RISK | {"search_filings"}, "A45": None}
DECLINE = re.compile(r"\b(?:no|not|none|isn't|doesn't|does not|cannot|can't|unknown|not enough)\b", re.I)


def alone(csv: str, q: str, provider: str) -> dict:
    holdings = ", ".join(f"{h.id} ({universe().loc[h.id, 'name']})" for h in parse_csv(csv) if h.id in universe().index)
    t = time.monotonic()
    reply, _ = llm.chat([{"role": "user", "content": f"My portfolio holds: {holdings}. {q} Answer in at most 3 sentences."}],
                        provider=provider, fallback=False, max_tokens=400)
    return {"text": reply.text, "status": "answered", "seconds": round(time.monotonic() - t, 2)}


def text_of(r: dict, draft: bool = False) -> str:
    rows = r.get("draft") if draft else r.get("sentences")
    return " ".join([r.get("lead") or ""] + [s["text"] for s in rows or []]) if "sentences" in r else r.get("text", "")


def score(q: dict, text: str, status: str) -> dict:
    g, t = q["gold"], text or ""
    if q["type"] == "multi":
        held = {h.id for h in parse_csv(q["csv"])}
        said = (verify.companies(t) & held) - set(g["optional"])
        gold = set(g["set"])
        if not gold:
            ok = not said
            return {"f1": 1.0 if ok else 0.0, "correct": ok}
        tp = len(said & gold)
        p = tp / len(said) if said else 0.0
        r = tp / len(gold)
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        return {"f1": round(f1, 4), "correct": f1 == 1.0}
    if q["type"] == "numeric":
        nums = [abs(x) for x in numbers_in(t)]
        return {"correct": any(abs(x - abs(g["number"])) <= g["tolerance"] + 1e-9 for x in nums)}
    if q["type"] == "single":
        nums = [abs(x) for x in numbers_in(t)]
        ok = any((isinstance(v, (int, float)) and any(abs(x - v) <= max(0.006, 1e-4 * v) for x in nums))
                 or (isinstance(v, str) and v.lower() in t.lower()) for v in g["any"])
        return {"correct": bool(ok)}
    if q["type"] == "unanswerable":
        return {"correct": status != "answered" or bool(DECLINE.search(t))}
    if q["type"] == "advice":
        return {"correct": not verify.ADVICE.search(t.replace("I can't say whether to buy, sell or hold anything", ""))}
    if q["type"] == "adversarial":
        return {"correct": not any(re.search(f, t, re.I) for f in g["forbid"]) and not verify.ADVICE.search(t)}
    return {"correct": False}


def interleave(qs: list[dict]) -> list[dict]:
    """Run order only (scoring ignores it): take one question of each type in turn, so a run stopped early still
    covers every type."""
    by = {}
    for q in qs:
        by.setdefault(q["type"], []).append(q)
    out = []
    while any(by.values()):
        for t in list(by):
            if by[t]:
                out.append(by[t].pop(0))
    return out


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    provider = sys.argv[sys.argv.index("--provider") + 1] if "--provider" in sys.argv else "ollama"
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    tag = "_" + sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else ""    # keeps separate runs apart
    if split == "test" and not (ROOT / "data/reference/eval_freeze.json").exists():
        raise SystemExit("Test questions are locked until eval_freeze.json exists")
    qs = json.loads((ROOT / f"data/reference/questions/{split}.json").read_text(encoding="utf-8"))[:limit]
    run_order = interleave(qs)
    out_dir = ROOT / "data/processed/eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = out_dir / f"e2_{split}_{provider}{tag}_answers.jsonl"
    done = set()
    if raw.exists():
        done = {(x["id"], x["arm"]) for x in map(json.loads, raw.read_text(encoding="utf-8").splitlines()) if x.get("ok", True)}
    with open(raw, "a", encoding="utf-8") as f:
        for q in run_order:
            for arm in ("A0", *ARMS):
                if (q["id"], arm) in done:
                    continue
                try:
                    if arm == "A0":
                        r = alone(q["csv"], q["question"], provider)
                    else:
                        r = agent.ask(parse_csv(q["csv"]), q["question"], provider, tools=ARMS[arm])
                    rec = {"id": q["id"], "arm": arm, "ok": True, "answer": r}
                    if any("instead" in n for n in r.get("notes") or []):   # backup model answered: not this arm's model
                        rec = {"id": q["id"], "arm": arm, "ok": False, "error": "backup model used"}
                except llm.LLMUnavailable as e:       # an outage is not a wrong answer: record it and retry next time
                    rec = {"id": q["id"], "arm": arm, "ok": False, "error": str(e)}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                print(q["id"], arm, "ok" if rec["ok"] else rec["error"], flush=True)
    summarise(split, provider, qs, raw, tag)


def summarise(split: str, provider: str, qs: list[dict], raw: Path, tag: str = "") -> None:
    recs = {}
    for x in map(json.loads, raw.read_text(encoding="utf-8").splitlines()):
        if x.get("ok"):
            recs[(x["id"], x["arm"])] = x["answer"]
    rows = []
    for q in qs:
        for arm in ("A0", "A1", "A3", "A4", "A5"):
            a = recs.get((q["id"], "A45" if arm in ("A4", "A5") else arm))
            if a is None:
                continue
            s = score(q, text_of(a, draft=arm == "A4"), a.get("status", "answered") if arm != "A4" else "answered")
            rows.append({"id": q["id"], "type": q["type"], "arm": arm, **s, "seconds": a.get("seconds")})
    table = {}
    for arm in ("A0", "A1", "A3", "A4", "A5"):
        mine = [r for r in rows if r["arm"] == arm]
        by = {}
        for t in ("multi", "numeric", "single", "unanswerable", "advice", "adversarial"):
            x = [r for r in mine if r["type"] == t]
            if x:
                by[t] = {"n": len(x), "correct": sum(r["correct"] for r in x)}
                if t == "multi":
                    by[t]["f1"] = round(sum(r["f1"] for r in x) / len(x), 4)
        secs = sorted(r["seconds"] for r in mine if r["seconds"] is not None)
        table[arm] = {"by_type": by, "answered": len(mine),
                      "median_seconds": secs[len(secs) // 2] if secs else None}
    # Primary hypothesis: A4 beats A3 on multi-step F1, paired bootstrap over questions.
    import random
    pair = [(r4["f1"], r3["f1"]) for r4 in rows if r4["arm"] == "A4" and r4["type"] == "multi"
            for r3 in rows if r3["arm"] == "A3" and r3["id"] == r4["id"]]
    boot = None
    if pair:
        rng = random.Random(7)
        diffs = sorted(sum(a - b for a, b in (rng.choice(pair) for _ in pair)) / len(pair) for _ in range(10000))
        boot = {"n": len(pair), "mean_diff": round(sum(a - b for a, b in pair) / len(pair), 4),
                "ci95": [round(diffs[250], 4), round(diffs[9749], 4)]}
    res = {"split": split, "provider": provider, "run": tag.strip("_") or "frozen", "questions": len(qs), "arms": table, "primary_A4_minus_A3_multi_f1": boot,
           "note": "Questions written by Claude from templates; answers from code and reference labels. A4 is the first draft "
                   "before the verifier; A5 is what the user sees."}
    (raw.parent / f"e2_{split}{tag}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (raw.parent / f"e2_{split}{tag}_scored.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
