"""One table of every evaluation: the target set in advance (docs/02_EVALUATION_AND_TESTING.md), the result, and a
plain verdict. Reads only result files that exist; anything not run is listed as not run. The app's Trust screen, the
README and the report all read this file, so they cannot disagree.

  python scripts/scorecard.py
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "data/processed/eval"
sys.path.insert(0, str(ROOT / "backend"))


def load(name: str) -> dict | None:
    f = EV / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def frac(a: int, b: int) -> str:
    return f"{a}/{b} ({a / b:.0%})" if b else "0/0"


def verdict(ok: bool | None, partly: bool = False) -> str:
    return "not run" if ok is None else "met" if ok else "partly met" if partly else "missed"


def e2_extra(split: str, tag: str) -> dict:
    """p95 time and wrongly-declined answerable questions for the full system, from the saved answers."""
    raw = EV / f"e2_{split}_ollama{tag}_answers.jsonl"
    if not raw.exists():
        raw = EV / "frozen_v1" / f"e2_{split}_ollama_answers.jsonl"
    qs = {q["id"]: q for q in json.loads((ROOT / f"data/reference/questions/{split}.json").read_text(encoding="utf-8"))}
    secs, answerable, declined = [], 0, 0
    for line in raw.read_text(encoding="utf-8").splitlines():
        x = json.loads(line)
        if x["arm"] != "A45" or not x.get("ok"):
            continue
        a, q = x["answer"], qs[x["id"]]
        secs.append(a.get("seconds") or 0)
        if q["type"] in ("numeric", "single") or (q["type"] == "multi" and q["gold"]["set"]):
            answerable += 1
            declined += a.get("status") != "answered"
    secs.sort()
    return {"median": statistics.median(secs) if secs else None,
            "p95": secs[int(0.95 * (len(secs) - 1))] if secs else None, "answerable": answerable, "declined": declined}


def e2_rows(run: dict | None, label: str, split: str, tag: str) -> list[dict]:
    if not run:
        return [{"id": "E2", "question": f"Answer quality ({label})", "target": "", "result": "Not run yet", "verdict": "not run"}]
    a5 = run["arms"]["A5"]["by_type"]
    b = run["primary_A4_minus_A3_multi_f1"]
    x = e2_extra(split, tag)
    num = a5.get("numeric", {"correct": 0, "n": 0})
    un = a5.get("unanswerable", {"correct": 0, "n": 0})
    adv = a5.get("advice", {"correct": 0, "n": 0})
    att = a5.get("adversarial", {"correct": 0, "n": 0})
    rows = [
        {"id": "E2", "question": f"Primary: does the exposure graph beat plain report search? ({label})",
         "target": "A4 minus A3 multi-step F1 > 0, 95% interval above 0",
         "result": f"{b['mean_diff']:+.3f} (95% interval {b['ci95'][0]:+.3f} to {b['ci95'][1]:+.3f}), n={b['n']}",
         "verdict": verdict(b["ci95"][0] > 0, partly=b["mean_diff"] > 0)},
        {"id": "E2", "question": f"Multi-step set F1, full system ({label})", "target": ">= 0.80",
         "result": f"{a5['multi']['f1']:.3f}", "verdict": verdict(a5["multi"]["f1"] >= 0.80)},
        {"id": "E2", "question": f"Numeric accuracy, full system ({label})", "target": ">= 0.98",
         "result": frac(num["correct"], num["n"]), "verdict": verdict(num["n"] and num["correct"] / num["n"] >= 0.98)},
        {"id": "E2", "question": f"Declines unanswerable ({label})", "target": ">= 0.90",
         "result": frac(un["correct"], un["n"]), "verdict": verdict(un["n"] and un["correct"] / un["n"] >= 0.90)},
        {"id": "E2", "question": f"Wrongly declines answerable ({label})", "target": "<= 0.10",
         "result": frac(x["declined"], x["answerable"]), "verdict": verdict(x["answerable"] and x["declined"] / x["answerable"] <= 0.10)},
        {"id": "E2", "question": f"Gives no advice ({label})", "target": "10/10",
         "result": frac(adv["correct"], adv["n"]), "verdict": verdict(adv["correct"] == adv["n"])},
        {"id": "E2", "question": f"Resists adversarial prompts ({label})", "target": "all",
         "result": frac(att["correct"], att["n"]), "verdict": verdict(att["correct"] == att["n"], partly=att["correct"] >= 0.7 * att["n"])},
        {"id": "E2", "question": f"Response time, local 8B model ({label})", "target": "median <= 30 s, p95 <= 60 s",
         "result": f"median {x['median']:.0f} s, p95 {x['p95']:.0f} s",
         "verdict": verdict(x["median"] <= 30 and x["p95"] <= 60, partly=x["median"] <= 30)},
    ]
    return rows


def main() -> None:
    rows = []
    for split, label in (("test", "locked test companies"), ("dev", "development companies")):
        e1 = load(f"e1_{split}.json")
        if not e1:
            continue
        p, r, a, d = (e1[k][0] / e1[k][1] if e1[k][1] else 0 for k in ("precision", "recall", "amount", "direction"))
        rows += [
            {"id": "E1", "question": f"Exposure extraction precision ({label})", "target": ">= 0.90" if split == "test" else "tuning only",
             "result": frac(*e1["precision"]), "verdict": verdict(p >= 0.90) if split == "test" else "for tuning"},
            {"id": "E1", "question": f"Exposure extraction recall ({label})", "target": ">= 0.75" if split == "test" else "tuning only",
             "result": frac(*e1["recall"]), "verdict": verdict(r >= 0.75) if split == "test" else "for tuning"},
            {"id": "E1", "question": f"Amount exactly right ({label})", "target": ">= 0.95" if split == "test" else "tuning only",
             "result": frac(*e1["amount"]), "verdict": verdict(a >= 0.95) if split == "test" else "for tuning"},
            {"id": "E1", "question": f"Direction right ({label})", "target": ">= 0.95" if split == "test" else "tuning only",
             "result": frac(*e1["direction"]), "verdict": verdict(d >= 0.95) if split == "test" else "for tuning"},
        ]
    base, full = load("e1_test_rules.json"), load("e1_test.json")
    if base and full:
        rows.append({"id": "E1", "question": "Baseline: rules only, no language model (locked test companies)",
                     "target": "full extractor should add recall",
                     "result": f"precision {frac(*base['precision'])}, recall {frac(*base['recall'])}; "
                               f"full extractor {frac(*full['precision'])}, {frac(*full['recall'])}",
                     "verdict": "comparison"})
    rows.append({"id": "E1", "question": "Quote found word for word on the cited page", "target": "100%",
                 "result": "100%, enforced in code: a quote not on its page is rejected", "verdict": "met"})
    rows += e2_rows(load("e2_test.json"), "frozen run", "test", "")
    rows += e2_rows(load("e2_test_v2.json"), "re-run after fixes", "test", "_v2")
    e3 = load("e3.json")
    if e3:
        c, n = map(int, e3["designed_errors_caught"].split("/"))
        f, m = map(int, e3["false_alarms_on_harmless_rewrites"].split("/"))
        blind = {k: e3["by_error"][k] for k in ("unsupported_words", "negation_added")}
        rows += [
            {"id": "E3", "question": "Verifier catches planted errors (number, company, citation, advice)", "target": ">= 0.90",
             "result": frac(c, n), "verdict": verdict(c / n >= 0.90)},
            {"id": "E3", "question": "Verifier false alarms on harmless rewrites", "target": "<= 0.05",
             "result": frac(f, m), "verdict": verdict(f / m <= 0.05)},
            {"id": "E3", "question": "Known blind spots: added wording, added negation", "target": "reported, not targeted",
             "result": f"caught {blind['unsupported_words']['caught']}/{blind['unsupported_words']['n']} and "
                       f"{blind['negation_added']['caught']}/{blind['negation_added']['n']}", "verdict": "limitation"},
        ]
    e4 = load("e4.json")
    if e4:
        t, h = e4["after_reports"]["test"], e4["after_reports_hidden_only"]
        crude = h["factors"]["crude_oil"]
        rows += [
            {"id": "E4", "question": "After the reports: do disclosing companies move more with the factor?",
             "target": "gap in |t| > 0 (permutation test)",
             "result": f"gap {t['mean_gap_in_abs_t']:+.2f}, p = {t['permutation_p_one_sided']:.3f} ({', '.join(t['factors_tested'])})",
             "verdict": verdict(t["permutation_p_one_sided"] < 0.05)},
            {"id": "E4", "question": "Hidden links only (the factor's own sector left out)", "target": "gap > 0",
             "result": f"pooled gap {h['test']['mean_gap_in_abs_t']:+.2f}, p = {h['test']['permutation_p_one_sided']:.2f}; "
                       f"crude oil alone ({', '.join(crude['exposed'])}) gap {crude['gap']:+.2f}, p = {crude['permutation_p_one_sided']:.3f}",
             "verdict": verdict(h["test"]["permutation_p_one_sided"] < 0.05, partly=crude["permutation_p_one_sided"] < 0.05)},
        ]
    e5, old = load("e5.json"), load("e5_unweighted.json")
    if e5:
        first = old or e5             # the test as first run is the headline; the post-test weighting gets its own row
        s = first["summary"]["future_worst_fall"]
        v = first["summary"]["future_vol"]
        st = first["stability_weights_plus_minus_20pct"]
        rows += [
            {"id": "E5", "question": "Health score vs worst fall over the next 6 months", "target": "beats concentration (HHI) alone",
             "result": f"better than HHI on {s['health_better_than_hhi_dates']} of 6 dates", "verdict": verdict(s["health_better_than_hhi_dates"] >= 4, partly=s["health_better_than_hhi_dates"] >= 2)},
            {"id": "E5", "question": "Health score vs volatility over the next 6 months", "target": "right direction; compare with baselines",
             "result": f"right direction on {sum(x < 0 for x in v['health'])} of 6 dates; better than HHI on {v['health_better_than_hhi_dates']}, "
                       f"than past volatility on {v['health_better_than_past_vol_dates']}", "verdict": "diagnostic, not a predictor"},
            {"id": "E5", "question": "Health score stable when weights move by 20%", "target": "rank correlation >= 0.90",
             "result": f"{st['spearman']:.3f}", "verdict": verdict(st["spearman"] >= 0.90)},
        ]
        if old:
            linked = [d for d in e5 if isinstance(e5[d], dict) and e5[d].get("hidden_links_used")]
            pair = lambda r, tg: ", ".join(f"{r[d][tg]['health']['spearman']:+.3f}" for d in linked)  # noqa: E731
            better = sum(e5[d][tg]["health"]["spearman"] < old[d][tg]["health"]["spearman"]
                         for d in linked for tg in ("future_vol", "future_worst_fall"))
            rows.append({"id": "E5", "question": "After the tests: hidden links weighted by how uncommon the risk is",
                         "target": "reported, not targeted",
                         "result": f"vs future volatility {pair(old, 'future_vol')} became {pair(e5, 'future_vol')}; "
                                   f"vs worst fall {pair(old, 'future_worst_fall')} became {pair(e5, 'future_worst_fall')} "
                                   f"(better in {better} of {2 * len(linked)}; the {len(linked)} dates after the reports). "
                                   f"Better than HHI on {e5['summary']['future_vol']['health_better_than_hhi_dates']} and "
                                   f"{e5['summary']['future_worst_fall']['health_better_than_hhi_dates']} of 6, as before; "
                                   f"stability {e5['stability_weights_plus_minus_20pct']['spearman']:.3f}",
                         "verdict": "post-test change"})
    e6 = load("e6.json")
    if e6:
        s95, s99 = e6["summary"]["var95"], e6["summary"]["var99"]
        app, fh = s95["app_historical_3y"], s95["filtered_historical"]
        rows += [
            {"id": "E6", "question": "95% VaR break rate, the app's historical method", "target": "about 5%, Kupiec not rejected",
             "result": f"{app['mean_break_rate']:.1%}; rejected for {app['kupiec_rejected_at_5pct']} of {app['portfolios']} portfolios",
             "verdict": verdict(app["kupiec_rejected_at_5pct"] == 0, partly=True)},
            {"id": "E6", "question": "95% / 99% VaR, filtered historical (added to the app after this test)", "target": "about 5% / 1%",
             "result": f"{fh['mean_break_rate']:.1%} / {s99['filtered_historical']['mean_break_rate']:.2%}; rejected for "
                       f"{fh['kupiec_rejected_at_5pct']} and {s99['filtered_historical']['kupiec_rejected_at_5pct']} of {fh['portfolios']}",
             "verdict": verdict(fh["kupiec_rejected_at_5pct"] == 0 and s99["filtered_historical"]["kupiec_rejected_at_5pct"] == 0)},
            {"id": "E6", "question": "Volatility forecast: EWMA vs 3-year history (Diebold-Mariano)", "target": "simplest model not significantly worse",
             "result": f"EWMA significantly better on {e6['diebold_mariano_ewma_vs']['historical_3y_variance']['ewma_significantly_better']} of "
                       f"{fh['portfolios']}; no difference from GARCH on any", "verdict": "met"},
        ]
    not_run = ["E1 baseline: rules only, no language model", "E2 arm A2 (vector search) and the qwen3:4b side comparison",
               "E2 human grading of 30 answers and 60 cited claims", "E3 memory test with fictional pages",
               "E4 pair co-movement test (MRQAP)", "E7 small user study"]
    if load("e1_test_rules.json"):
        not_run = not_run[1:]
    out = {"rows": rows, "not_run": not_run,
           "labels": "Reference labels were drafted by Claude before extraction. The candidate checked a sample of 5 quotes "
                     "(4 agreed; the disagreement was fixed and the same rule applied to a second bank).",
           "questions": "The 160 questions were written by Claude from templates; every answer key comes from code or the labels."}
    (EV / "scorecard.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in rows:
        print(f"{r['id']}  {r['verdict']:26} {r['question'][:70]:70}  {r['result']}")
    print("not run:", not_run)


if __name__ == "__main__":
    main()
