import httpx
import pytest
from pydantic import BaseModel

from app.gateway import gemini
from app.gateway.openrouter import OpenRouterLLM


class Out(BaseModel):
    text: str


def _llm(handler, monkeypatch):
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    llm = gemini.GeminiLLM("k", "a", True, ["b", "gone"])
    llm.client = httpx.Client(transport=httpx.MockTransport(handler))
    return llm


def test_gemini_retries_overloaded_models(monkeypatch):
    calls = []

    def handler(req):
        model = req.url.path.split("/")[-1].split(":")[0]
        calls.append(model)
        if model == "gone":
            return httpx.Response(404)
        if len(calls) < 4:
            return httpx.Response(503)
        part = {"text": '{"text": "ok"}'}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}]})

    assert _llm(handler, monkeypatch).complete("t", Out, {}).text == "ok"
    assert calls == ["a", "b", "gone", "a"]


def test_gemini_404_does_not_hide_503(monkeypatch):
    def handler(req):
        return httpx.Response(404 if "/gone:" in req.url.path else 503)

    with pytest.raises(gemini.LLMError, match="server error: 503"):
        _llm(handler, monkeypatch).complete("t", Out, {})


def test_openrouter_key_cleanup():
    assert OpenRouterLLM('Bearer "sk-or-v1-x"', privacy_consent=True).keys == ["sk-or-v1-x"]
    with pytest.raises(ValueError, match="sk-or-v1-"):
        OpenRouterLLM("AIzaSyExample", privacy_consent=True)
