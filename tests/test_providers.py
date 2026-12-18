"""Unit tests for HTTP LLM providers, JSON fence stripping, retries, and OpenRouter fallback."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.config import Settings
from backend.llm.providers import (
    LLMProviderError,
    OpenRouterProvider,
    _strip_json_fences,
    get_llm_provider,
)


def test_strip_json_fences_handles_markdown_and_prose():
    fenced = '```json\n{"a": 1}\n```'
    assert json.loads(_strip_json_fences(fenced)) == {"a": 1}

    prosed = 'Here is the extracted JSON:\n{"lab_name": "Apex", "observations": []}\nThanks!'
    assert json.loads(_strip_json_fences(prosed)) == {"lab_name": "Apex", "observations": []}


def test_openrouter_fallback_on_429_and_records_winning_model(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):  # noqa: A002
        model = json["model"]
        calls.append(model)
        if model == "model-a:free":
            return httpx.Response(429, text="rate limited")
        body = {
            "model": "model-b:free",
            "choices": [
                {
                    "message": {
                        "content": '{"lab_name":"Apex","package_name":"Basic","collection_date":"2026-01-01","observations":[]}'
                    }
                }
            ],
            "usage": {"prompt_tokens": 111, "completion_tokens": 22},
        }
        return httpx.Response(200, json=body)

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    provider = OpenRouterProvider(
        api_key="test-key",
        model="model-a:free",
        fallback_models=["model-b:free"],
    )
    res = provider.extract_report("dummy redacted text")
    assert calls == ["model-a:free", "model-b:free"]
    assert res.provider == "openrouter"
    assert res.model == "model-b:free"
    # Shared provider.model must NOT be mutated across concurrent requests (R2)
    assert provider.model == "model-a:free"
    assert res.prompt_tokens == 111
    assert res.completion_tokens == 22
    assert res.data.lab_name == "Apex"


def test_openrouter_retries_once_on_invalid_json(monkeypatch: pytest.MonkeyPatch):
    attempt = {"n": 0}

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):  # noqa: A002
        attempt["n"] += 1
        if attempt["n"] == 1:
            content = "not valid json"
        else:
            content = '{"lab_name":"Metro","package_name":"Gold","collection_date":"2026-07-30","observations":[]}'
        return httpx.Response(
            200,
            json={
                "model": json["model"],
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    provider = OpenRouterProvider(api_key="test-key", model="model-a:free")
    res = provider.extract_report("dummy")
    assert attempt["n"] == 2
    assert res.data.lab_name == "Metro"


def test_get_llm_provider_selects_openrouter():
    cfg = Settings(
        llm_provider="openrouter",
        openrouter_api_key="test-key",
        openrouter_model="google/gemma-4-31b-it:free",
        openrouter_fallback_models="openrouter/free",
    )
    prov = get_llm_provider(cfg)
    assert isinstance(prov, OpenRouterProvider)

    with pytest.raises(LLMProviderError):
        OpenRouterProvider(api_key="")
