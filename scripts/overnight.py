"""The long unattended run: re-read all 30 reports, freeze the system, then run the evaluations that need the local model.

  python scripts/overnight.py

Needs no internet (only the local Ollama model). Safe to start again after a stop: finished steps are skipped and the
answer evaluation continues from its saved answers. Progress: data/processed/overnight/log.txt and status.json.
"""
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/overnight"
OUT.mkdir(parents=True, exist_ok=True)
LOG = OUT / "log.txt"
STATUS = OUT / "status.json"
FREEZE = ROOT / "data/reference/eval_freeze.json"
PY = sys.executable


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def status() -> dict:
    return json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}


def mark(step: str, state: str, **extra) -> None:
    s = status()
    s[step] = {"state": state, "at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", **extra}
    STATUS.write_text(json.dumps(s, indent=1), encoding="utf-8")


def keep_awake() -> None:
    """Stop Windows sleeping while this process runs (the screen may still turn off)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    except (AttributeError, OSError):
        pass


def wait_for_ollama() -> None:
    while True:
        try:
            if httpx.get("http://localhost:11434/api/tags", timeout=10).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        log("Ollama is not answering; checking again in 60 s")
        time.sleep(60)


def run(step: str, args: list[str], tries: int = 1) -> str:
    """Run a script, keep its full output in its own file, return the output."""
    text = ""
    for k in range(tries):
        wait_for_ollama()
        log(f"start {step} {' '.join(args)}" + (f" (try {k + 1})" if k else ""))
        mark(step, "running")
        t = time.time()
        with open(OUT / f"{step}.txt", "w", encoding="utf-8") as f:     # written as it goes, so progress can be watched
            p = subprocess.run([PY, "-u", *args], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        text = (OUT / f"{step}.txt").read_text(encoding="utf-8", errors="replace")
        mins = (time.time() - t) / 60
        if p.returncode == 0:
            log(f"done  {step} in {mins:.0f} min")
            mark(step, "done", minutes=round(mins))
            return text
        log(f"FAILED {step} (exit {p.returncode}) after {mins:.0f} min: {text.strip().splitlines()[-1:] }")
        mark(step, "failed", minutes=round(mins))
        time.sleep(30)
    return text


def write_freeze() -> None:
    files = sorted([*ROOT.glob("backend/hiddenlink/**/*.py"), *ROOT.glob("data/reference/labels/*.json"),
                    *ROOT.glob("data/reference/questions/*.json"), ROOT / "data/reference/factors.json",
                    ROOT / "data/reference/universe.csv", ROOT / "data/reference/split.json",
                    *[ROOT / f"scripts/{n}" for n in ("run_extraction.py", "eval_e1.py", "eval_e2.py", "make_questions.py")],
                    *[ROOT / f"data/processed/{n}.json" for n in ("exposures", "evidence", "covered", "passages")]])
    FREEZE.write_text(json.dumps({
        "frozen_at": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
        "rule": "Written after all tuning on the dev companies and dev questions. The test split was not run before this "
                "file existed. Any later change to a file listed here is a change after the freeze and is reported.",
        "files": {str(f.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in files if f.exists()},
    }, indent=1), encoding="utf-8")
    log(f"freeze written: {FREEZE.relative_to(ROOT)}")


def main() -> None:
    keep_awake()
    log("overnight run started")
    done = {k for k, v in status().items() if v["state"] == "done"}

    if "extract" not in done:
        out = run("extract", ["scripts/run_extraction.py"])
        if "FAILED" in out:                       # a timeout on one report: the second pass reuses every cached page
            run("extract_retry", ["scripts/run_extraction.py"])
            out = (OUT / "extract_retry.txt").read_text(encoding="utf-8")
        fails = [ln for ln in out.splitlines() if "FAILED" in ln]
        mark("extract", "done", failed=fails)
        if fails:
            log(f"still failing after the retry: {fails}")

    if not FREEZE.exists():
        write_freeze()

    for split in ("dev", "test"):
        if f"e1_{split}" not in done:
            run(f"e1_{split}", ["scripts/eval_e1.py", split])

    for split in ("test", "dev"):                 # the locked test set first; dev only if the night is long enough
        if f"e2_{split}" not in done:
            run(f"e2_{split}", ["scripts/eval_e2.py", split, "--provider", "ollama"], tries=3)
            run(f"e2_{split}_retry", ["scripts/eval_e2.py", split, "--provider", "ollama"])   # redoes only failed answers
            mark(f"e2_{split}", "done")

    log("overnight run finished")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                        # leave a readable trace instead of a silent stop
        log(f"STOPPED: {type(e).__name__}: {e}")
        raise
