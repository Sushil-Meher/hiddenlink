"""Fix the dev/test split once, by seeded draw, before any report is read. Refuses to overwrite."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from hiddenlink.universe import universe  # noqa: E402

out = ROOT / "data/reference/split.json"
if out.exists():
    raise SystemExit("split already fixed")
DEV_LABELLED = ["ASIANPAINT", "INDIGO", "APOLLOTYRE", "TCS", "PIDILITIND"]   # named in the plan
rng = random.Random(20261126)
rest = sorted(set(universe().index) - set(DEV_LABELLED))
dev_more = sorted(rng.sample(rest, 5))
test = sorted(set(rest) - set(dev_more))
out.write_text(json.dumps({"seed": 20261126, "dev": sorted(DEV_LABELLED + dev_more), "dev_labelled": DEV_LABELLED,
                           "test": test, "test_labelled": sorted(rng.sample(test, 8))}, indent=2))
