"""Paths and fixed policy constants. Health weights were set in the plan before any testing."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
REFERENCE, RAW, PROCESSED = DATA / "reference", DATA / "raw", DATA / "processed"
TRADING_DAYS = 252

HEALTH_WEIGHTS = {"diversification": 25, "concentration": 20, "hidden_links": 25,
                  "risk_drawdown": 20, "fund_overlap": 10}
LIMITS = {"single_stock": 0.15, "sector": 0.35, "group": 0.25, "fund_overlap": 0.50}
