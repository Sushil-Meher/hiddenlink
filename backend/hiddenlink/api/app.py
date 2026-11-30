"""HiddenLink REST API, version 1.

Security choices: API key on every data route (constant-time compare), per-key rate limit, portfolios visible only to the
key that created them, upload size limit, one error format that never leaks internals, and a request ID on every reply.
"""

import hashlib
import hmac
import json
import logging
import os
import threading
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

from .. import llm, service, store
from ..agent import agent, search
from ..config import PROCESSED, REFERENCE, ROOT
from ..engine.portfolio import MAX_ROWS, Holding, PortfolioError, parse_csv
from ..engine.stress import SCENARIOS
from ..universe import universe

log = logging.getLogger("hiddenlink")
MAX_UPLOAD = 200_000
RATE_LIMIT, RATE_WINDOW = 120, 60.0
DEMO_KEY = "demo-key"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


class HoldingIn(BaseModel):
    id: str = Field(min_length=1, max_length=40, examples=["TCS"])
    kind: str = Field(pattern="^(stock|fund|cash)$", examples=["stock"])
    quantity: float = Field(gt=0, allow_inf_nan=False, examples=[30])
    cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class PortfolioIn(BaseModel):
    holdings: list[HoldingIn] = Field(min_length=1, max_length=MAX_ROWS)


class Created(BaseModel):
    portfolio_id: str
    holdings: int


class StressIn(BaseModel):
    portfolio_id: str
    scenario: str = Field(examples=list(SCENARIOS)[:1])


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=agent.MAX_QUESTION, examples=["Which holdings share crude oil risk?"])


class SwitchIn(BaseModel):
    enabled: bool


SAMPLES = [("looks_diversified", "Looks diversified", "Eight well-known stocks in six sectors"),
           ("control_diversified", "Genuinely diversified", "Ten stocks in ten sectors, for comparison"),
           ("group_heavy", "Group heavy", "Four stocks from two business groups"),
           ("fund_heavy", "Fund heavy", "Three funds plus two stocks the funds already own")]
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


class RateLimiter:
    def __init__(self, limit: int, window: float):
        self.limit, self.window, self._hits, self._lock = limit, window, {}, threading.Lock()

    def check(self, key: str) -> float | None:
        """None if allowed, otherwise seconds to wait."""
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return self.window - (now - q[0])
            q.append(now)
            return None


def _keys() -> list[str]:
    return [k.strip() for k in (os.environ.get("HL_API_KEYS") or DEMO_KEY).split(",") if k.strip()]


def _warm() -> None:
    """Load data before the first visitor, who would otherwise wait several seconds. Missing data must not stop the server."""
    try:
        service.analyse(parse_csv((REFERENCE / "portfolios" / "looks_diversified.csv").read_text(encoding="utf-8")))
        service.data_date()
        search.find("risk")
    except Exception:
        log.exception("warm-up failed; data will load on first use")


@asynccontextmanager
async def _lifespan(_: FastAPI):
    _warm()
    yield


def create_app(rate_limit: int = RATE_LIMIT, warm: bool = False) -> FastAPI:
    app = FastAPI(title="HiddenLink Portfolio Intelligence API", version="1.0.0",
                  description="Portfolio risk, fund look-through and evidence-backed hidden links. Describes risk; gives no advice.",
                  docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json", redoc_url=None, lifespan=_lifespan if warm else None)
    portfolios, limiter = store.PortfolioStore(), RateLimiter(rate_limit, RATE_WINDOW)
    ask_limiter = RateLimiter(10, RATE_WINDOW)

    def _error(request: Request, status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
        rid = getattr(request.state, "request_id", "")
        return JSONResponse({"error": {"code": code, "message": message, "request_id": rid}}, status,
                            {**(headers or {}), "X-Request-ID": rid})

    @app.middleware("http")
    async def context(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        size = request.headers.get("content-length", "0")
        if size.isdigit() and int(size) > MAX_UPLOAD + 20_000:
            return _error(request, 413, "too_large", f"Request is larger than {MAX_UPLOAD // 1000} KB")
        try:
            resp = await call_next(request)
        except Exception:
            log.exception("request %s failed", request.state.request_id)
            return _error(request, 500, "internal_error", "Something went wrong. Quote the request ID when reporting it.")
        resp.headers["X-Request-ID"] = request.state.request_id
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith("/api/v1/docs"):      # the docs page loads its own script
            resp.headers["Content-Security-Policy"] = CSP
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    @app.exception_handler(ApiError)
    async def _api(request: Request, e: ApiError):
        return _error(request, e.status, e.code, e.message, e.headers)

    @app.exception_handler(PortfolioError)
    async def _pf(request: Request, e: PortfolioError):
        return _error(request, 422, "invalid_portfolio", str(e))

    @app.exception_handler(RequestValidationError)
    async def _val(request: Request, e: RequestValidationError):
        first = e.errors()[0]
        where = ".".join(str(x) for x in first["loc"] if x != "body")
        return _error(request, 422, "invalid_request", f"{where}: {first['msg']}" if where else first["msg"])

    @app.exception_handler(HTTPException)
    async def _http(request: Request, e: HTTPException):
        return _error(request, e.status_code, {404: "not_found", 405: "method_not_allowed"}.get(e.status_code, "http_error"),
                      str(e.detail))

    def owner(x_api_key: Annotated[str | None, Header()] = None) -> str:
        given = (x_api_key or "").encode()
        ok = False
        for k in _keys():
            ok |= hmac.compare_digest(given, k.encode())
        if not ok:
            raise ApiError(401, "unauthorised", "A valid X-API-Key header is required")
        who = hashlib.sha256(given).hexdigest()
        if (wait := limiter.check(who)) is not None:
            raise ApiError(429, "rate_limited", "Too many requests", {"Retry-After": str(max(1, int(wait) + 1))})
        return who

    Owner = Annotated[str, Depends(owner)]

    def mine(who: Owner, portfolio_id: str) -> list[Holding]:
        h = portfolios.get(who, portfolio_id)
        if h is None:
            raise ApiError(404, "not_found", "Portfolio not found")
        return h

    Mine = Annotated[list[Holding], Depends(mine)]

    @app.get("/api/v1/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "version": app.version, "prices_to": service.data_date(), "companies": len(universe()),
                "companies_read": len(store.covered()), "funds": len(store.funds()),
                "llm_enabled": llm.enabled(), "benchmarks": service.benchmark_kind()}

    @app.get("/api/v1/instruments", tags=["system"])
    def instruments(_: Owner) -> dict:
        return {"stocks": universe()[["symbol", "name", "sector"]].to_dict("records"),
                "funds": [{"code": k, "name": v["name"], "as_of": v["as_of"], "category": v.get("category", "")}
                          for k, v in sorted(store.funds().items())],
                "others": {i: n for f in store.funds().values() for i, n in f.get("names", {}).items()},
                "scenarios": [{"id": k, "label": v[2]} for k, v in SCENARIOS.items()]}

    @app.get("/api/v1/samples", tags=["system"])
    def samples(_: Owner) -> dict:
        return {"samples": [{"id": i, "name": n, "description": d,
                             "csv": (REFERENCE / "portfolios" / f"{i}.csv").read_text(encoding="utf-8")} for i, n, d in SAMPLES]}

    @app.get("/api/v1/evaluation", tags=["system"])
    def evaluation(_: Owner) -> dict:
        """Only results that were really produced. A test that has not been run is reported as not run."""
        done = {}
        for f in sorted((PROCESSED / "eval").glob("*.json")):
            done[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        ev = store.evidence()
        return {"results": done, "evidence": {"total": len(ev), "checked_by_person": sum(bool(e.reviewed_by) for e in ev.values()),
                "by_grade": {g: sum(e.method.startswith(g) for e in ev.values()) for g in "ABC"}},
                "companies_read": sorted(store.covered()), "companies_not_read": sorted(set(universe().index) - store.covered())}

    @app.post("/api/v1/assistant/switch", tags=["system"])
    def switch(body: SwitchIn, who: Owner, x_admin_key: Annotated[str | None, Header()] = None) -> dict:
        admin = (os.environ.get("HL_ADMIN_KEY") or "").encode()
        if not admin:
            raise ApiError(403, "not_configured", "Set HL_ADMIN_KEY to use the switch")
        if not hmac.compare_digest((x_admin_key or "").encode(), admin):
            raise ApiError(403, "forbidden", "The admin key is not correct")
        os.environ["LLM_ENABLED"] = "true" if body.enabled else "false"
        log.warning("assistant switched %s", "on" if body.enabled else "off")
        return {"llm_enabled": llm.enabled()}

    def _add(who: str, holdings: list[Holding]) -> Created:
        service.validate(holdings)
        return Created(portfolio_id=portfolios.add(who, holdings), holdings=len(holdings))

    @app.post("/api/v1/portfolio", status_code=201, tags=["portfolio"])
    def create(body: PortfolioIn, who: Owner) -> Created:
        rows = ["id,kind,quantity,cost"]
        for h in body.holdings:
            if any(c in h.id for c in ',"\r\n'):
                raise PortfolioError("id contains characters that are not allowed")
            rows.append(f"{h.id},{h.kind},{h.quantity!r},{'' if h.cost is None else repr(h.cost)}")
        return _add(who, parse_csv("\n".join(rows)))      # one parser, so both routes follow the same rules

    @app.post("/api/v1/portfolio/upload", status_code=201, tags=["portfolio"])
    async def upload(who: Owner, file: Annotated[UploadFile, File(description="CSV: id, kind, quantity[, cost]")]) -> Created:
        raw = await file.read(MAX_UPLOAD + 1)
        if len(raw) > MAX_UPLOAD:
            raise ApiError(413, "too_large", f"File is larger than {MAX_UPLOAD // 1000} KB")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ApiError(415, "unsupported_file", "The file is not a UTF-8 text CSV") from None
        if "\x00" in text:
            raise ApiError(415, "unsupported_file", "The file is not a text CSV")
        return _add(who, parse_csv(text))

    @app.delete("/api/v1/portfolio/{portfolio_id}", status_code=204, tags=["portfolio"])
    def delete(portfolio_id: str, who: Owner) -> None:
        if not portfolios.delete(who, portfolio_id):
            raise ApiError(404, "not_found", "Portfolio not found")

    P = "/api/v1/portfolio/{portfolio_id}"

    @app.get(P + "/summary", tags=["analysis"])
    def summary(h: Mine) -> dict:
        a = service.analyse(h)
        return {"as_of": service.data_date(), "health": a.health, "weights": a.weights, "look_through": asdict(a.lt),
                "sectors": a.sectors, "groups": a.groups, "unpriced": a.unpriced,
                "coverage": {"prices": a.price_coverage, "disclosures": a.coverage, "unknown": a.lt.unknown}}

    @app.get(P + "/risk", tags=["analysis"])
    def risk(h: Mine) -> dict:
        a = service.analyse(h)
        return {"risk": a.risk, "price_coverage": a.price_coverage,
                "note": None if a.risk else "Not enough price history to measure risk"}

    @app.get(P + "/benchmark", tags=["analysis"])
    def benchmark(h: Mine) -> dict:
        return {"comparisons": service.analyse(h).benchmarks, "growth": service.growth(h)}

    @app.get(P + "/funds/overlap", tags=["analysis"])
    def overlap(h: Mine) -> dict:
        return {"pairs": [{"a": a, "b": b, "overlap": v} for a, b, v in service.analyse(h).overlaps]}

    @app.get(P + "/exposures", tags=["analysis"])
    def exposures(h: Mine) -> dict:
        a = service.analyse(h)
        return {"links": [asdict(x) for x in a.links], "coverage": a.coverage, "unknown": a.lt.unknown,
                "note": "Exposure is not a forecast of loss. Companies not yet read are unknown, not safe."}

    @app.get(P + "/graph", tags=["analysis"])
    def graph(h: Mine) -> dict:
        return service.graph_view(h)

    @app.get(P + "/insights", tags=["analysis"])
    def insights(h: Mine) -> dict:
        return {"insights": [asdict(i) for i in service.analyse(h).insights]}

    @app.post(P + "/ask", tags=["assistant"])
    def ask(h: Mine, body: AskIn, who: Owner) -> dict:
        if (wait := ask_limiter.check(who)) is not None:
            raise ApiError(429, "rate_limited", "Too many questions", {"Retry-After": str(max(1, int(wait) + 1))})
        try:
            return agent.ask(h, body.question)
        except llm.LLMUnavailable as e:
            raise ApiError(503, "assistant_unavailable", str(e)) from None
        except ValueError as e:
            raise ApiError(422, "invalid_request", str(e)) from None

    @app.post("/api/v1/stress-test", tags=["analysis"])
    def stress(body: StressIn, who: Owner) -> dict:
        return service.stress(mine(who, body.portfolio_id), body.scenario)

    @app.get("/api/v1/evidence/{evidence_id}", tags=["evidence"])
    def evidence(evidence_id: str, _: Owner) -> dict:
        e = store.evidence().get(evidence_id)
        if e is None:
            raise ApiError(404, "not_found", "Evidence not found")
        return asdict(e)

    dist = (ROOT / "web" / "dist").resolve()

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def site(path: str):
        """The built web app. Unknown paths get index.html so that page links work; nothing outside dist is served."""
        if path.startswith("api/"):
            raise ApiError(404, "not_found", "Not Found")
        f = (dist / path).resolve()
        if path and f.is_file() and f.is_relative_to(dist):
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
        if not (dist / "index.html").is_file():
            raise ApiError(404, "not_found", "The web app has not been built. See the README.")
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app(warm=True)
