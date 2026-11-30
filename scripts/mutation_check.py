"""Break the engine on purpose, one line at a time. Every break must be caught by the tests.

Each mutation runs in a temporary copy, so the real source is never modified.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = "backend/hiddenlink/engine/"
D = "backend/hiddenlink/docs/"
S = "backend/hiddenlink/service.py"
G = E + "graph.py"
ST = "backend/hiddenlink/store.py"
A = "backend/hiddenlink/api/app.py"
IN = E + "insights.py"
V = "backend/hiddenlink/agent/verify.py"
AG = "backend/hiddenlink/agent/agent.py"
T = "backend/hiddenlink/agent/tools.py"
MUTATIONS = [
    (E + "risk.py", "np.maximum(wealth.cummax(), 1.0)", "wealth.cummax()", "drawdown ignores starting value"),
    (E + "risk.py", "np.quantile(r, 1 - level)", "np.quantile(r, level)", "VaR uses wrong tail"),
    (E + "risk.py", "r[r <= q].mean()", "r.mean()", "ES not a tail average"),
    (E + "risk.py", "(1 - lam) * v * v", "lam * v * v", "EWMA weight wrong"),
    (E + "risk.py", "(w**2).sum()", "w.sum()", "HHI not squared"),
    (E + "risk.py", ".std(ddof=1) * np.sqrt(TRADING_DAYS))\n\n\ndef ewma", ".std(ddof=0) * np.sqrt(TRADING_DAYS))\n\n\ndef ewma", "population std"),
    (E + "risk.py", "(w @ np.sqrt(np.diag(cov))) ** 2", "(w @ np.sqrt(np.diag(cov)))", "diversification ratio not squared"),
    (E + "risk.py", "(1 + r).prod() ** (TRADING_DAYS / len(r))", "(1 + r).prod() ** (365 / len(r))", "CAGR day count"),
    (E + "exposure.py", "breadth * (1 - max(shares.values()))", "breadth * max(shares.values())", "hidden score inverted"),
    (E + "exposure.py", "0.0 if len(shares) == 1 else", "breadth if len(shares) == 1 else", "single sector not zero"),
    (E + "exposure.py", "* (1 - e.hedged)", "* e.hedged", "hedge inverted"),
    (E + "exposure.py", "if None not in (e.direction, e.materiality, e.hedged):", "if None not in (e.direction, e.materiality):", "missing hedge not skipped"),
    (E + "exposure.py", "held = {e.symbol: weights[e.symbol] for e in rows}", "held = {(e.symbol, n): weights[e.symbol] for n, e in enumerate(rows)}", "double counting"),
    (E + "exposure.py", "total = sum(weights.values()) + unknown", "total = sum(weights.values())", "coverage ignores unknown"),
    (E + "portfolio.py", "out.unknown += w * max(0.0, 1.0 - known)", "pass", "unidentified fund weight dropped"),
    (E + "portfolio.py", "                out.unknown += w\n", "                pass\n", "unknown fund dropped"),
    (E + "portfolio.py", "min(a[s], b[s])", "max(a[s], b[s])", "overlap uses max"),
    (E + "portfolio.py", "if s not in (CASH, UNKNOWN))", "if True)", "cash counted as overlap"),
    (E + "health.py", "/ sum(p.out_of for p in known)", "/ 100", "missing part treated as zero"),
    (E + "stress.py", "weights[s] / w * chg[s]", "weights[s] / total * chg[s]", "missing holdings dilute loss"),
    (D + "evidence.py", "if not on_page(q, page_text):", "if False:", "quote not checked on page"),
    (D + "evidence.py", "if not mentions(factor, q) and not", "if not mentions(factor, str(page_text)) and not", "factor only needed on page"),
    (D + "evidence.py", 'if factor != "interest_rate":', "if False:", "any factor may use a heading"),
    (D + "evidence.py", "last is not None and last.group(1)", "last is not None", "any heading counts"),
    (D + "evidence.py", "for n in numbers_in(q))", "for n in numbers_in(str(page_text)))", "amount only needed on page"),
    (D + "evidence.py", 'return Verdict("review", ("no amount to check",))', 'return Verdict("accept", ())', "no-amount auto-accepted"),
    (D + "evidence.py", "if len(found) == 1 else None", "if found else None", "contradictory units accepted"),
    (D + "tables.py", "0 <= h <= 100", "0 <= h", "hedge over 100% accepted"),
    (D + "tables.py", "_cells(page, t), text", "t.extract(), text", "scrambled table reader"),
    (D + "tables.py", "if amount is not None and row_unit else None", 'if amount is not None else None', "unit guessed"),
    (D + "reader.py", "MIN_SCORE = 3.0", "MIN_SCORE = 0.0", "irrelevant pages routed"),
    (S, "shares = [w / known for w in lt.weights.values()]", "shares = list(lt.weights.values())", "unknown dilutes concentration"),
    (S, "default=0.0) if coverage >= MIN_COVERAGE else None", "default=0.0)", "low coverage scored as safe"),
    (G, "direction=None, materiality=None, hedged=None)", ")", "child hedge carried to parent"),
    (G, "derived=True, evidence=[])", "derived=False, evidence=[])", "rule step shown as disclosed"),
    (ST, "s is None or s.owner != owner or time", "s is None or time", "other users can read"),
    (ST, "if s is None or s.owner != owner:", "if s is None:", "other users can delete"),
    (A, "if not ok:", "if False:", "no API key needed"),
    (A, "(wait := limiter.check(who))", "(wait := None)", "no rate limit"),
    (A, "if len(raw) > MAX_UPLOAD:", "if False:", "no upload limit"),
    (IN, "if w > LIMITS[\"single_stock\"]:", "if w >= LIMITS[\"single_stock\"]:", "limit boundary"),
    (D + "rows.py", "r.page > b.page or", "r.page < b.page or", "standalone preferred over consolidated"),
    (D + "rows.py", "or _SKIP.search(r[0]) ", "", "fixed-rate debt counted"),
    (D + "rows.py", "n = numbers_in(vals[0])", 'n = numbers_in(" ".join(vals))', "prior-year value taken"),
    (AG, "or now == done:", ":", "repeated tool calls not stopped"),
    (D + "evidence.py", "(?<!fixed )interest rate", "interest rate", "fixed-rate heading accepted"),
    ("backend/hiddenlink/data/prices.py", "px.dropna().pct_change(fill_method=None).iloc[1:]", "px.pct_change(fill_method=None).iloc[1:].dropna()", "gap days lost from the path"),
    (AG, "if f.caveat and f.id not in said:", "if False:", "caveat can be left out"),
    ("backend/hiddenlink/data/funds.py", "            arb += pct\n            continue\n", "            pass\n", "arbitrage counted as equity"),
    ("backend/hiddenlink/data/funds.py", "            started = False\n            continue\n", "            break\n", "foreign section dropped"),
    (V, "if ADVICE.search(text):", "if False:", "advice allowed"),
    (V, "numbers(text) - numbers(src)", "numbers(text) - numbers(text)", "invented numbers allowed"),
    (V, "companies(text) - companies(src)", "set()", "wrong company allowed"),
    (V, "    if not cited:\n", "    if False:\n", "uncited sentence allowed"),
    (AG, "if v.ok:", "if True:", "verifier ignored"),
    (AG, "if _ADVICE_Q.search(q):", "if False:", "advice questions answered"),
    (AG, "    if not llm.enabled():", "    if False:", "kill switch ignored"),
    (T, "if k in allowed", "if True", "tool arguments not restricted"),
    (A, "except llm.LLMUnavailable as e:", "except KeyError as e:", "model outage not handled"),
    ("backend/hiddenlink/universe.py", "total % 10 == 0", "total % 10 >= 0", "ISIN check disabled"),
    ("backend/hiddenlink/data/prices.py", "(blocking if split else review)", "review", "unadjusted split not blocked"),
]


def main() -> int:
    survived = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "p"
        work.mkdir()
        shutil.copytree(ROOT / "backend", work / "backend", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data" / "reference", work / "data" / "reference")
        shutil.copy(ROOT / "pyproject.toml", work)
        cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
        if subprocess.run(cmd, cwd=work, capture_output=True).returncode != 0:
            print("Baseline tests fail; fix them first")
            return 2
        todo = [m for m in MUTATIONS if len(sys.argv) < 2 or any(x in m[0] for x in sys.argv[1:])]
        for file, old, new, label in todo:
            p = work / file
            src = p.read_text(encoding="utf-8")
            if src.count(old) != 1:
                print(f"SETUP ERROR {label}: pattern found {src.count(old)} times")
                survived.append(label)
                continue
            p.write_text(src.replace(old, new), encoding="utf-8")
            caught = subprocess.run(cmd, cwd=work, capture_output=True).returncode == 1
            p.write_text(src, encoding="utf-8")
            print("caught  " if caught else "SURVIVED", label)
            if not caught:
                survived.append(label)
    print(f"{len(todo) - len(survived)}/{len(todo)} caught")
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
