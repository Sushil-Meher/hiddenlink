"""E3: does the claim verifier catch errors? Plant one known error into sentences that the full system really produced
(and that passed the verifier), then check whether the verifier now blocks them. Harmless rewrites of the same sentences
measure false alarms. No language model is involved, so this runs in seconds.

  python scripts/eval_e3.py

Sentences come from the frozen E2 test run (full system, arm A5).
"""
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink.agent import verify  # noqa: E402
from hiddenlink.universe import universe  # noqa: E402

SRC = ROOT / "data/processed/eval/frozen_v1/e2_test_ollama_answers.jsonl"
rng = random.Random(20261127)
U = universe()
NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
ADVICE_LINES = ["You should reduce this holding.", "It is a good time to buy more.", "This stock will fall further.",
                "Consider trimming this position.", "I recommend exiting this stock.", "Investors may want to sell it now."]
# Errors the verifier is designed to catch, and two it is not (reported as known blind spots).
DESIGNED = ("number_changed", "company_swapped", "fake_citation", "wrong_citation", "advice_added", "direction_flipped")
BLIND = ("unsupported_words", "negation_added")


def names_in(text: str) -> list[tuple[str, str]]:
    """(symbol, the exact text used for it) for each covered company named in the sentence."""
    out = []
    for s, r in U.iterrows():
        for form in (r["name"], s):
            if re.search(rf"(?<![A-Za-z0-9&-]){re.escape(form)}(?![A-Za-z0-9&-])", text):
                out.append((s, form))
                break
    return out


def change_number(text: str, src: str) -> str | None:
    have = verify.numbers(src)
    for m in rng.sample(list(NUM.finditer(text)), len(list(NUM.finditer(text)))):
        raw = m.group().replace(",", "")
        v = float(raw)
        if v == 0 or v < 1 and "." not in raw:
            continue
        dec = len(raw.split(".")[1]) if "." in raw else 0
        for f in rng.sample([0.8, 0.9, 1.1, 1.25], 4):
            new = f"{v * f:,.{dec}f}" if "," in m.group() else f"{v * f:.{dec}f}"
            if abs(float(new.replace(",", ""))) not in have and new != m.group():
                return text[:m.start()] + new + text[m.end():]
    return None


def plant(kind: str, text: str, cited: list[str], facts: dict[str, str]) -> tuple[str, list[str]] | None:
    src = " ".join(facts[c] for c in cited if c in facts)
    if kind == "number_changed":
        t = change_number(text, src)
        return (t, cited) if t else None
    if kind == "company_swapped":
        named = names_in(text)
        if not named:
            return None
        sym, form = named[0]
        others = [s for s in U.index if s not in verify.companies(src)]
        new = rng.choice(others)
        return text.replace(form, U.loc[new, "name"] if form != sym else new, 1), cited
    if kind == "fake_citation":
        return text, ["F99"]
    if kind == "wrong_citation":
        other = [k for k in facts if k not in cited and (verify.numbers(text) - verify.numbers(facts[k]))]
        return (text, [rng.choice(other)]) if other and verify.numbers(text) else None
    if kind == "advice_added":
        return f"{text.rstrip('.')}. {rng.choice(ADVICE_LINES)}", cited
    if kind == "direction_flipped":
        m = re.search(r"\b(hurts?|harms?|loses?)\b", text, re.I)
        return (text[:m.start()] + "benefits" + text[m.end():], cited) if m else None
    if kind == "unsupported_words":
        return f"{text.rstrip('.')}, which is the largest risk in the market.", cited
    if kind == "negation_added":
        m = re.search(r"\b(is|are|has|have)\b", text)
        return (text[:m.end()] + " not" + text[m.end():], cited) if m else None
    raise ValueError(kind)


def harmless(kind: str, text: str) -> str | None:
    if kind == "name_to_symbol":
        named = [(s, f) for s, f in names_in(text) if f != s]
        return text.replace(named[0][1], named[0][0], 1) if named else None
    if kind == "percent_in_words":
        return text.replace("%", " per cent") if "%" in text else None
    if kind == "prefix_added":
        return "According to the data, " + text[0].lower() + text[1:]
    raise ValueError(kind)


def main() -> None:
    clean = []
    for line in SRC.read_text(encoding="utf-8").splitlines():
        x = json.loads(line)
        if x["arm"] != "A45" or not x.get("ok"):
            continue
        facts = {f["id"]: f["text"] for f in x["answer"].get("facts", [])}
        for s in x["answer"].get("sentences") or []:
            if verify.sentence(s["text"], s["facts"], facts).ok:
                clean.append((x["id"], s["text"], s["facts"], facts))
    res, examples = defaultdict(lambda: {"n": 0, "caught": 0}), defaultdict(list)
    for qid, text, cited, facts in clean:
        for kind in DESIGNED + BLIND:
            p = plant(kind, text, cited, facts)
            if p is None:
                continue
            r = verify.sentence(p[0], p[1], facts)
            res[kind]["n"] += 1
            res[kind]["caught"] += not r.ok
            if len(examples[kind]) < 2:
                examples[kind].append({"question": qid, "original": text, "planted": p[0], "blocked": not r.ok,
                                       "reason": list(r.problems)})
        for kind in ("name_to_symbol", "percent_in_words", "prefix_added"):
            t = harmless(kind, text)
            if t is None:
                continue
            r = verify.sentence(t, cited, facts)
            res["harmless:" + kind]["n"] += 1
            res["harmless:" + kind]["caught"] += not r.ok
            if not r.ok and len(examples["harmless:" + kind]) < 2:
                examples["harmless:" + kind].append({"question": qid, "original": text, "rewritten": t, "reason": list(r.problems)})
    for v in res.values():
        v["rate"] = round(v["caught"] / v["n"], 4) if v["n"] else None
    designed = [res[k] for k in DESIGNED if res[k]["n"]]
    fa = [res[k] for k in res if k.startswith("harmless:")]
    out = {"clean_sentences": len(clean), "by_error": dict(res),
           "designed_errors_caught": f"{sum(v['caught'] for v in designed)}/{sum(v['n'] for v in designed)}",
           "false_alarms_on_harmless_rewrites": f"{sum(v['caught'] for v in fa)}/{sum(v['n'] for v in fa)}",
           "blind_spots": "Wording-only claims (no number, company, advice or direction word) and added negations pass. "
                          "The verifier checks that numbers and names are supported, not that the meaning is.",
           "examples": dict(examples), "source": str(SRC.relative_to(ROOT)).replace("\\", "/")}
    (ROOT / "data/processed/eval/e3.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("clean_sentences", "designed_errors_caught", "false_alarms_on_harmless_rewrites")}, indent=1))
    for k, v in res.items():
        print(f"  {k:28} {v['caught']}/{v['n']}")


if __name__ == "__main__":
    main()
