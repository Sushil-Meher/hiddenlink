"""One small interface over the language models. Provider and model come from .env; keys are never logged or returned."""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field

import httpx
from dotenv import load_dotenv

from .config import PROCESSED, ROOT

load_dotenv(ROOT / ".env")
CACHE = PROCESSED / "llm_cache"
OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
GROQ = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL") or "qwen3:8b"


class LLMUnavailable(RuntimeError):
    """The message is safe to show to the user."""


@dataclass
class Reply:
    text: str
    tool_calls: list[dict] = field(default_factory=list)     # [{"id", "name", "arguments"}]
    provider: str = ""
    model: str = ""
    tokens: int = 0
    stop: str = ""


def enabled() -> bool:
    return os.environ.get("LLM_ENABLED", "true").lower() == "true"


def _ollama(messages, schema, tools, max_tokens) -> Reply:
    body = {"model": OLLAMA_MODEL, "messages": messages, "stream": False, "think": False, "keep_alive": "30m",
            "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": max_tokens}}
    if schema:
        body["format"] = schema
    if tools:
        body["tools"] = tools
    r = None
    for attempt in range(3):                       # a long page on a busy machine can take minutes; try again
        try:
            r = httpx.post(f"{OLLAMA}/api/chat", json=body, timeout=900)
            break
        except httpx.TimeoutException:
            if attempt == 2:
                raise LLMUnavailable("The local model took too long to answer") from None
        except httpx.HTTPError:                    # Ollama restarting or briefly refusing connections
            if attempt == 2:
                raise LLMUnavailable("The local model (Ollama) is not reachable") from None
            time.sleep(20)
    if r.status_code != 200:
        raise LLMUnavailable(f"The local model returned an error ({r.status_code})")
    d = r.json()
    calls = [{"id": f"c{i}", "name": c["function"]["name"], "arguments": c["function"].get("arguments") or {}}
             for i, c in enumerate(d["message"].get("tool_calls") or [])]
    return Reply(d["message"].get("content", ""), calls, "ollama", OLLAMA_MODEL,
                 d.get("prompt_eval_count", 0) + d.get("eval_count", 0), d.get("done_reason", ""))


def _groq(messages, schema, tools, max_tokens) -> Reply:
    key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        raise LLMUnavailable("No Groq key is set")
    body = {"model": GROQ_MODEL, "messages": messages, "temperature": 0, "seed": 7, "max_completion_tokens": max_tokens,
            "reasoning_effort": "low"}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema, "strict": True}}
    if tools:
        body["tools"] = tools
    try:
        r = httpx.post(GROQ, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=60)
    except httpx.HTTPError:
        raise LLMUnavailable("Groq is not reachable") from None
    if r.status_code == 429:
        raise LLMUnavailable("The Groq free limit has been reached")
    if r.status_code != 200:
        raise LLMUnavailable(f"Groq returned an error ({r.status_code})")
    d = r.json()
    m = d["choices"][0]["message"]
    calls = []
    for c in m.get("tool_calls") or []:
        try:
            args = json.loads(c["function"]["arguments"] or "{}")
        except json.JSONDecodeError:
            args = {"_invalid": True}
        calls.append({"id": c["id"], "name": c["function"]["name"], "arguments": args})
    return Reply(m.get("content") or "", calls, "groq", GROQ_MODEL, d.get("usage", {}).get("total_tokens", 0),
                 d["choices"][0].get("finish_reason", ""))


_PROVIDERS = {"ollama": _ollama, "groq": _groq}


def chat(messages, *, schema=None, tools=None, max_tokens=1200, provider: str | None = None, fallback=True,
         cache=False) -> tuple[Reply, str | None]:
    """Returns the reply and a note when the backup model was used. Cached replies are for extraction and tests only."""
    if not enabled():
        raise LLMUnavailable("AI features are switched off")
    first = provider or os.environ.get("LLM_PROVIDER", "groq")
    key = None
    if cache:
        model = GROQ_MODEL if first == "groq" else OLLAMA_MODEL
        blob = json.dumps([first, model, messages, schema, tools, max_tokens], sort_keys=True).encode()
        key = CACHE / f"{hashlib.sha256(blob).hexdigest()}.json"
        if key.exists():
            return Reply(**json.loads(key.read_text(encoding="utf-8"))), None
    note = None
    try:
        out = _PROVIDERS[first](messages, schema, tools, max_tokens)
    except LLMUnavailable as e:
        if not fallback or first == "ollama":
            raise
        note = f"{e}. Answered by the local model instead."
        out = _ollama(messages, schema, tools, max_tokens)
    if key and note is None and out.stop != "length":
        CACHE.mkdir(parents=True, exist_ok=True)
        key.write_text(json.dumps(out.__dict__), encoding="utf-8")
    return out, note
