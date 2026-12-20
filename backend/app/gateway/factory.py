"""Provider factory. A key from the UI overrides .env and is never stored."""

import time
from typing import Any

from app.config import Settings
from app.gateway.base import LLMError
from app.gateway.deepseek import DeepSeekLLM
from app.gateway.gemini import GeminiLLM
from app.gateway.offline import OfflineLLM
from app.gateway.ollama import OllamaLLM
from app.gateway.openrouter import OpenRouterLLM
from app.models import LLMParams


class TracingLLM:
    """Records each call (task, ms, ok) so the UI can show what happened."""

    def __init__(self, inner: Any) -> None:
        self.inner, self.trace = inner, []

    def complete(self, task: str, schema: type, inputs: dict[str, object]) -> Any:
        t0 = time.time()
        try:
            res = self.inner.complete(task, schema, inputs)
        except LLMError as e:
            self.trace.append({"task": task, "ms": int((time.time() - t0) * 1000), "error": str(e)})
            raise
        self.trace.append({"task": task, "ms": int((time.time() - t0) * 1000)})
        return res


def providers_info(s: Settings) -> dict[str, Any]:
    return {
        "default": s.llm_provider,
        "providers": {
            "fake": {"ready": True, "model": "offline (без ИИ)"},
            "gemini": {"ready": bool(s.gemini_api_key), "model": s.gemini_model},
            "deepseek": {"ready": bool(s.deepseek_api_key), "model": s.deepseek_model},
            "openrouter": {
                "ready": bool(s.openrouter_api_key),
                "model": s.openrouter_model or "auto",
            },
            "ollama": {"ready": True, "model": s.ollama_model},
        },
    }


def build_llm(p: LLMParams, s: Settings) -> TracingLLM:
    ok = p.consent or s.llm_privacy_consent
    if p.provider == "fake":
        return TracingLLM(OfflineLLM())
    if p.provider == "gemini":
        m = p.model or s.gemini_model
        fb = [x for x in s.gemini_fallback_models.split(",") if x.strip() and x.strip() != m]
        return TracingLLM(GeminiLLM(p.api_key or s.gemini_api_key, m, ok, fb))
    if p.provider == "deepseek":
        m = p.model or s.deepseek_model
        return TracingLLM(DeepSeekLLM(p.api_key or s.deepseek_api_key, m, s.deepseek_base_url, ok))
    if p.provider == "openrouter":
        m = p.model or s.openrouter_model
        return TracingLLM(
            OpenRouterLLM(p.api_key or s.openrouter_api_key, m, s.openrouter_base_url, ok)
        )
    if p.provider == "ollama":
        return TracingLLM(OllamaLLM(s.ollama_base_url, p.model or s.ollama_model, True))
    raise ValueError(f"Unknown provider: {p.provider}")
