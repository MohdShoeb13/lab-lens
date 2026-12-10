"""Thin httpx-based adapters for OpenAI (primary), Google Gemini, and Anthropic Claude.

Zero heavy vendor SDK dependency conflicts, full transparency on timeouts/retries/token usage,
and strict Pydantic validation on every structured JSON response.
"""

from __future__ import annotations

import json
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from backend.config import Settings
from backend.llm.base import (
    EXTRACTION_SYSTEM_PROMPT,
    QA_SYSTEM_PROMPT,
    LLMCallResult,
    LLMProvider,
)
from backend.llm.mock_provider import MockLLMProvider
from backend.schemas import GroundedAnswer, LongitudinalSnapshot, RawReportExtraction


TModel = TypeVar("TModel", bound=BaseModel)


class LLMProviderError(Exception):
    pass


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
    # Fallback: extract outermost JSON object if the model wrapped prose around it
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    return text


def _build_qa_user_prompt(question: str, snapshot: LongitudinalSnapshot, mode: str) -> str:
    payload = snapshot.model_dump(mode="json")
    if mode == "brief":
        instruction = (
            "Generate a concise, non-diagnostic Doctor-Prep Brief covering: "
            "(1) persistent out-of-range markers with citations, "
            "(2) lab reference interval drift events that could mislead naive comparisons, "
            "(3) markers not measured in the latest package, and "
            "(4) 4-5 specific questions the patient should ask their physician."
        )
    else:
        instruction = f"User question: {question}"
    return f"{instruction}\n\nVERIFIED LONGITUDINAL SNAPSHOT JSON:\n{json.dumps(payload, indent=2)}"


class _BaseHTTPProvider:
    name: str
    model: str

    def _call_json(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        raise NotImplementedError

    def _invoke_typed(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[TModel],
    ) -> LLMCallResult[TModel]:
        t0 = time.perf_counter()
        last_err: Exception | None = None
        prompt_tokens = 0
        completion_tokens = 0

        for attempt in range(2):
            extra = ""
            if attempt == 1 and last_err is not None:
                extra = f"\n\nPREVIOUS RESPONSE FAILED JSON VALIDATION ({last_err}). Return strictly valid JSON matching the schema."
            raw_text, p_tok, c_tok = self._call_json(system_prompt, user_prompt + extra)
            prompt_tokens += p_tok
            completion_tokens += c_tok
            try:
                parsed_json = json.loads(_strip_json_fences(raw_text))
                model_obj = schema_cls.model_validate(parsed_json)
                latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
                return LLMCallResult(
                    data=model_obj,
                    provider=self.name,
                    model=self.model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                )
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = exc

        raise LLMProviderError(f"{self.name} ({self.model}) failed structured JSON validation after 2 attempts: {last_err}")

    def extract_report(self, redacted_text: str) -> LLMCallResult[RawReportExtraction]:
        return self._invoke_typed(
            EXTRACTION_SYSTEM_PROMPT,
            f"Extract all lab observations from this redacted PDF text:\n\n{redacted_text}",
            RawReportExtraction,
        )

    def answer_question(
        self,
        question: str,
        snapshot: LongitudinalSnapshot,
        mode: str = "qa",
    ) -> LLMCallResult[GroundedAnswer]:
        result = self._invoke_typed(
            QA_SYSTEM_PROMPT,
            _build_qa_user_prompt(question, snapshot, mode),
            GroundedAnswer,
        )
        enriched = result.data.model_copy(
            update={"provider": self.name, "model": self.model, "latency_ms": result.latency_ms}
        )
        return LLMCallResult(
            data=enriched,
            provider=result.provider,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms,
        )


class OpenAIProvider(_BaseHTTPProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini") -> None:
        if not api_key:
            raise LLMProviderError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        self.api_key = api_key
        self.model = model

    def _call_json(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=45.0,
        )
        if resp.status_code >= 400:
            raise LLMProviderError(f"OpenAI API error {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
        usage = body.get("usage", {})
        return content, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))


class GeminiProvider(_BaseHTTPProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        self.api_key = api_key
        self.model = model

    def _call_json(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        resp = httpx.post(
            url,
            params={"key": self.api_key},
            json={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                },
            },
            timeout=45.0,
        )
        if resp.status_code >= 400:
            raise LLMProviderError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        content = body["candidates"][0]["content"]["parts"][0]["text"]
        usage = body.get("usageMetadata", {})
        return (
            content,
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
        )


class AnthropicProvider(_BaseHTTPProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str = "claude-3-5-haiku-latest") -> None:
        if not api_key:
            raise LLMProviderError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.")
        self.api_key = api_key
        self.model = model

    def _call_json(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "max_tokens": 4096,
                "temperature": 0.0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=45.0,
        )
        if resp.status_code >= 400:
            raise LLMProviderError(f"Anthropic API error {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        content = body["content"][0]["text"]
        usage = body.get("usage", {})
        return content, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


class OpenRouterProvider(_BaseHTTPProvider):
    """OpenRouter OpenAI-compatible adapter with ordered free-model fallback on 429/5xx/timeouts."""

    name = "openrouter"

    def __init__(
        self,
        api_key: str,
        model: str = "nvidia/nemotron-3.5-super-vl:free",
        fallback_models: list[str] | None = None,
    ) -> None:
        if not api_key:
            raise LLMProviderError("OPENROUTER_API_KEY is required when LLM_PROVIDER=openrouter.")
        self.api_key = api_key
        self.model = model
        self._candidates = [model] + [m for m in (fallback_models or []) if m and m != model]

    def _post_openrouter(self, payload: dict) -> httpx.Response:
        return httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/MohdShoeb13/lab-lens",
                "X-Title": "LabLens",
            },
            json=payload,
            timeout=90.0,
        )

    def _call_json(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        last_err = ""
        for candidate in self._candidates:
            payload: dict = {
                "model": candidate,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            # Disable extended reasoning on hybrid reasoning models for fast deterministic JSON
            if "nemotron" in candidate.lower():
                payload["reasoning"] = {"enabled": False}

            try:
                resp = self._post_openrouter(payload)
            except httpx.TimeoutException as exc:
                last_err = f"{candidate} -> timeout: {exc}"
                continue

            # If a model rejects optional parameters (response_format or reasoning), retry once without them
            if resp.status_code == 400 and any(k in resp.text.lower() for k in ("response_format", "reasoning")):
                payload.pop("response_format", None)
                payload.pop("reasoning", None)
                try:
                    resp = self._post_openrouter(payload)
                except httpx.TimeoutException as exc:
                    last_err = f"{candidate} -> timeout after param strip: {exc}"
                    continue

            if resp.status_code in {404, 429, 502, 503, 504}:
                last_err = f"{candidate} -> HTTP {resp.status_code}: {resp.text[:200]}"
                continue
            if resp.status_code >= 400:
                raise LLMProviderError(f"OpenRouter API error ({candidate}) {resp.status_code}: {resp.text[:300]}")

            body = resp.json()
            choices = body.get("choices") or []
            if not choices:
                last_err = f"{candidate} -> empty choices: {str(body)[:200]}"
                continue
            content = choices[0].get("message", {}).get("content") or ""
            if not content.strip():
                last_err = f"{candidate} -> empty message content"
                continue
            self.model = body.get("model") or candidate
            usage = body.get("usage", {})
            return content, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))

        raise LLMProviderError(f"All OpenRouter candidate models failed ({len(self._candidates)} tried): {last_err}")


def get_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "openrouter":
        fallbacks = [m.strip() for m in settings.openrouter_fallback_models.split(",") if m.strip()]
        return OpenRouterProvider(
            api_key=settings.openrouter_api_key,
            model=settings.openrouter_model,
            fallback_models=fallbacks,
        )
    if settings.llm_provider == "openai":
        return OpenAIProvider(api_key=settings.openai_api_key, model=settings.openai_model)
    if settings.llm_provider == "gemini":
        return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)
    if settings.llm_provider == "anthropic":
        return AnthropicProvider(api_key=settings.anthropic_api_key, model=settings.anthropic_model)
    return MockLLMProvider()
