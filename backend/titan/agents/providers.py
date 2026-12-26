"""Model providers behind one small interface. Keys stay on the server. Unknown prices stay unknown."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from ..config import Settings, get_settings
from ..security import redact_text


class ProviderError(Exception):
    pass


class ProviderUnavailable(ProviderError):
    pass


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    label: str  # model | replay
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    cost_usd: float | None  # None = unknown
    attempts: int = 1


_cooldown_until: dict[str, float] = {}
_failures: dict[str, int] = {}


def reset_breakers() -> None:
    _cooldown_until.clear()
    _failures.clear()


class Provider:
    name = "base"
    label = "model"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.s = settings
        cat = settings.model_catalog().get("models", {}).get(self.name, {})
        self.cat = cat
        self.model = settings.llm_model or cat.get("default_model", "")
        self.base_url = (settings.llm_base_url or cat.get("base_url", "")).rstrip("/")
        self.transport = transport

    def configured(self) -> tuple[bool, str]:
        return False, "not configured"

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        with httpx.Client(timeout=self.s.llm_timeout_s, transport=self.transport) as client:
            r = client.post(url, headers=headers, json=body)
        if r.status_code in (401, 403):
            raise ProviderError(f"{self.name}: credentials rejected (HTTP {r.status_code})")
        if r.status_code == 429 or r.status_code >= 500:
            raise httpx.TransportError(f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: request rejected (HTTP {r.status_code})")
        return r.json()

    def _call(self, messages: list[dict], max_tokens: int) -> tuple[str, int | None, int | None]:
        raise NotImplementedError

    def complete(self, messages: list[dict], max_tokens: int = 500) -> Completion:
        ok, why = self.configured()
        if not ok:
            raise ProviderUnavailable(why)
        if time.monotonic() < _cooldown_until.get(self.name, 0):
            raise ProviderUnavailable(f"{self.name} is cooling down after repeated failures")
        last = ""
        t0 = time.perf_counter()
        for attempt in range(1, self.s.llm_retries + 2):
            try:
                text, tin, tout = self._call(messages, max_tokens)
                _failures[self.name] = 0
                return Completion(text, self.name, self.model, self.label, tin, tout, (time.perf_counter() - t0) * 1000, self._cost(tin, tout), attempt)
            except (httpx.TransportError, httpx.TimeoutException, ValueError, KeyError) as exc:
                last = redact_text(f"{type(exc).__name__}: {exc}")[:200]
                if attempt <= self.s.llm_retries:
                    time.sleep(min(0.25 * 2 ** (attempt - 1), 2.0) if self.transport is None else 0)
        _failures[self.name] = _failures.get(self.name, 0) + 1
        if _failures[self.name] >= 2:
            _cooldown_until[self.name] = time.monotonic() + self.s.llm_cooldown_s
        raise ProviderError(f"{self.name} failed after {self.s.llm_retries + 1} attempt(s): {last}")

    def _cost(self, tin: int | None, tout: int | None) -> float | None:
        pi, po = self.cat.get("usd_per_1k_input"), self.cat.get("usd_per_1k_output")
        if pi is None or po is None or tin is None or tout is None:
            return None
        return round(tin / 1000 * pi + tout / 1000 * po, 6)


class OpenAICompatible(Provider):
    key = ""

    def configured(self) -> tuple[bool, str]:
        if not self.key:
            return False, f"{self.name}: no API key on the server"
        if not self.model or not self.base_url:
            return False, f"{self.name}: no model or base URL configured"
        return True, "configured"

    def _call(self, messages, max_tokens):
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "temperature": 0}
        if self.cat.get("json_mode"):
            body["response_format"] = {"type": "json_object"}
        data = self._post(f"{self.base_url}/chat/completions", {"Authorization": f"Bearer {self.key}"}, body)
        usage = data.get("usage") or {}
        return data["choices"][0]["message"]["content"], usage.get("prompt_tokens"), usage.get("completion_tokens")


class HuggingFace(OpenAICompatible):
    name = "huggingface"

    def __init__(self, settings, transport=None):
        super().__init__(settings, transport)
        self.key = settings.hf_token


class Groq(OpenAICompatible):
    name = "groq"

    def __init__(self, settings, transport=None):
        super().__init__(settings, transport)
        self.key = settings.groq_key


class Ollama(Provider):
    name = "ollama"

    def configured(self) -> tuple[bool, str]:
        return (bool(self.model and self.base_url), "configured" if self.model and self.base_url else "ollama: no model or base URL configured")

    def _call(self, messages, max_tokens):
        body = {"model": self.model, "messages": messages, "stream": False, "options": {"num_predict": max_tokens, "temperature": 0}}
        if self.cat.get("json_mode"):
            body["format"] = "json"
        data = self._post(f"{self.base_url}/api/chat", {}, body)
        return data["message"]["content"], data.get("prompt_eval_count"), data.get("eval_count")


class Replay(Provider):
    """Plays back recorded responses from a file. For tests and clearly labelled replay mode only:
    its output is never presented as a live model call."""

    name = "replay"
    label = "replay"

    def __init__(self, settings, transport=None):
        super().__init__(settings, transport)
        self.model = "recorded-fixture"
        self._i = 0
        self._items: list[str] = []
        if settings.replay_file:
            try:
                with open(settings.replay_file, encoding="utf-8") as fh:
                    self._items = [x if isinstance(x, str) else json.dumps(x) for x in json.load(fh)["responses"]]
            except (OSError, ValueError, KeyError):
                self._items = []

    def configured(self) -> tuple[bool, str]:
        return (bool(self._items), "configured" if self._items else "replay: no recorded responses file")

    def _call(self, messages, max_tokens):
        if self._i >= len(self._items):
            raise ProviderError("replay: recorded responses exhausted")
        text = self._items[self._i]
        self._i += 1
        return text, None, None

    def _cost(self, tin, tout):
        return 0.0


REGISTRY: dict[str, type[Provider]] = {"huggingface": HuggingFace, "groq": Groq, "ollama": Ollama, "replay": Replay}


def get_provider(settings: Settings | None = None, transport: httpx.BaseTransport | None = None) -> Provider | None:
    s = settings or get_settings()
    cls = REGISTRY.get(s.llm_provider)
    return cls(s, transport) if cls else None


def status(settings: Settings | None = None) -> dict:
    s = settings or get_settings()
    p = get_provider(s)
    if p is None:
        return {"provider": "none", "configured": False, "detail": "No model provider configured. Offline calculations are unaffected.",
                "label": None, "model": None}
    ok, why = p.configured()
    priced = p.cat.get("usd_per_1k_input") is not None and p.cat.get("usd_per_1k_output") is not None
    return {"provider": p.name, "configured": ok, "detail": why, "label": p.label, "model": p.model or None,
            "price": "configured" if priced else "unknown", "token_ceiling": s.llm_token_ceiling, "cost_ceiling_usd": s.llm_cost_ceiling_usd,
            "live_verified": False}
