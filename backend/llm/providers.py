"""Thin httpx-based adapters for OpenAI, Google Gemini, Anthropic Claude, and OpenRouter.

Zero heavy vendor SDK dependency conflicts, pooled httpx.Client reuse, bounded overall
deadlines, retry/backoff on transient errors, and strict Pydantic validation on every response.
"""

from __future__ import annotations

import json
import logging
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


logger = logging.getLogger("lablens.llm")
TModel = TypeVar("TModel", bound=BaseModel)
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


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
    """Serialize only the clinical fields needed by the LLM (no filenames or raw evidence snippets)."""
    compact_payload = {
        "report_dates": snapshot.report_dates,
        "series": [
            {
                "canonical_code": s.canonical_code,
                "display_name": s.display_name,
                "category": s.category,
                "canonical_unit": s.canonical_unit,
                "latest_flag": s.latest_flag,
                "persistent_out_of_range": s.persistent_out_of_range,
                "not_measured_in_latest": s.not_measured_in_latest,
                "points": [
                    {
                        "collection_date": p.collection_date,
                        "lab_name": p.lab_name,
                        "raw_value": p.raw_value,
                        "raw_unit": p.raw_unit,
                        "canonical_value": p.canonical_value,
                        "canonical_unit": p.canonical_unit,
                        "unit_converted": p.unit_converted,
                        "raw_ref_interval": p.raw_ref_interval,
                        "flag_status": p.flag_status,
                    }
                    for p in s.points
                ],
            }
            for s in snapshot.series
        ],
        "persistent_flags": snapshot.persistent_flags,
        "interval_drift_events": [d.model_dump(mode="json") for d in snapshot.interval_drift_events],
        "assay_splits_preserved": snapshot.assay_splits_preserved,
        "not_measured_in_latest": snapshot.not_measured_in_latest,
        "unscored_observations": snapshot.unscored_observations,
    }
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
    return (
        f"{instruction}\n\nVERIFIED LONGITUDINAL SNAPSHOT JSON:\n"
        f"{json.dumps(compact_payload, separators=(',', ':'))}"
    )


class _BaseHTTPProvider:
    name: str
    model: str
    overall_timeout_seconds: float = 60.0
    per_request_timeout_seconds: float = 45.0
    retry_base_delay: float = 0.5

    def __init__(self) -> None:
        self._client = httpx.Client()

    def _remaining_timeout(self, deadline: float, cap: float | None = None) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LLMProviderError(f"{self.name} request exceeded overall deadline.")
        limit = cap if cap is not None else self.per_request_timeout_seconds
        return min(limit, remaining)

    def _post_with_retry(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict,
        deadline: float,
        max_retries: int = 2,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            timeout = self._remaining_timeout(deadline)
            try:
                resp = self._client.post(url, headers=headers, json=json_body, timeout=timeout)
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < max_retries:
                    delay = min(self.retry_base_delay * (2**attempt), max(0.0, deadline - time.monotonic()))
                    if delay > 0:
                        time.sleep(delay)
                    continue
                raise LLMProviderError(f"{self.name} network error: {exc.__class__.__name__}.") from exc

            if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
                delay = min(self.retry_base_delay * (2**attempt), max(0.0, deadline - time.monotonic()))
                if delay > 0:
                    time.sleep(delay)
                continue
            return resp

        raise LLMProviderError(f"{self.name} failed after retries: {last_exc}")

    def _call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        deadline: float,
        max_tokens: int | None = None,
    ) -> tuple[str, int, int, str]:
        raise NotImplementedError

    def _invoke_typed(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[TModel],
        *,
        max_tokens: int | None = None,
    ) -> LLMCallResult[TModel]:
        t0 = time.perf_counter()
        deadline = time.monotonic() + self.overall_timeout_seconds
        last_err: Exception | None = None
        prompt_tokens = 0
        completion_tokens = 0
        used_model = self.model

        for attempt in range(2):
            if time.monotonic() >= deadline:
                raise LLMProviderError(f"{self.name} ({used_model}) exceeded overall deadline.")
            extra = ""
            if attempt == 1 and last_err is not None:
                extra = (
                    f"\n\nPREVIOUS RESPONSE FAILED JSON VALIDATION ({last_err}). "
                    "Return strictly valid JSON matching the schema."
                )
            raw_text, p_tok, c_tok, used_model = self._call_json(
                system_prompt,
                user_prompt + extra,
                deadline=deadline,
                max_tokens=max_tokens,
            )
            prompt_tokens += p_tok
            completion_tokens += c_tok
            try:
                parsed_json = json.loads(_strip_json_fences(raw_text))
                model_obj = schema_cls.model_validate(parsed_json)
                latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
                return LLMCallResult(
                    data=model_obj,
                    provider=self.name,
                    model=used_model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                )
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = exc

        raise LLMProviderError(
            f"{self.name} ({used_model}) failed structured JSON validation after 2 attempts."
        )

    def extract_report(self, redacted_text: str) -> LLMCallResult[RawReportExtraction]:
        return self._invoke_typed(
            EXTRACTION_SYSTEM_PROMPT,
            f"Extract all lab observations from this redacted PDF text:\n\n{redacted_text}",
            RawReportExtraction,
            max_tokens=8192,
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
            max_tokens=4096,
        )
        enriched = result.data.model_copy(
            update={"provider": result.provider, "model": result.model, "latency_ms": result.latency_ms}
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

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", overall_timeout_seconds: float = 60.0) -> None:
        if not api_key:
            raise LLMProviderError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        super().__init__()
        self.api_key = api_key
        self.model = model
        self.overall_timeout_seconds = overall_timeout_seconds

    def _call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        deadline: float,
        max_tokens: int | None = None,
    ) -> tuple[str, int, int, str]:
        resp = self._post_with_retry(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json_body={
                "model": self.model,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            deadline=deadline,
        )
        if resp.status_code >= 400:
            logger.warning("OpenAI API error %s: %s", resp.status_code, resp.text[:300])
            raise LLMProviderError(f"OpenAI API request failed (HTTP {resp.status_code}).")
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
        usage = body.get("usage", {})
        return content, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)), self.model


class GeminiProvider(_BaseHTTPProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", overall_timeout_seconds: float = 60.0) -> None:
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        super().__init__()
        self.api_key = api_key
        self.model = model
        self.overall_timeout_seconds = overall_timeout_seconds

    def _call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        deadline: float,
        max_tokens: int | None = None,
    ) -> tuple[str, int, int, str]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        resp = self._post_with_retry(
            url,
            headers={
                "x-goog-api-key": self.api_key,
                "Content-Type": "application/json",
            },
            json_body={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                },
            },
            deadline=deadline,
        )
        if resp.status_code >= 400:
            logger.warning("Gemini API error %s: %s", resp.status_code, resp.text[:300])
            raise LLMProviderError(f"Gemini API request failed (HTTP {resp.status_code}).")
        body = resp.json()
        content = body["candidates"][0]["content"]["parts"][0]["text"]
        usage = body.get("usageMetadata", {})
        return (
            content,
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
            self.model,
        )


class AnthropicProvider(_BaseHTTPProvider):
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-haiku-latest",
        overall_timeout_seconds: float = 60.0,
    ) -> None:
        if not api_key:
            raise LLMProviderError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.")
        super().__init__()
        self.api_key = api_key
        self.model = model
        self.overall_timeout_seconds = overall_timeout_seconds

    def _call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        deadline: float,
        max_tokens: int | None = None,
    ) -> tuple[str, int, int, str]:
        resp = self._post_with_retry(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body={
                "model": self.model,
                "max_tokens": max_tokens or 8192,
                "temperature": 0.0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            deadline=deadline,
        )
        if resp.status_code >= 400:
            logger.warning("Anthropic API error %s: %s", resp.status_code, resp.text[:300])
            raise LLMProviderError(f"Anthropic API request failed (HTTP {resp.status_code}).")
        body = resp.json()
        if body.get("stop_reason") == "max_tokens":
            raise LLMProviderError("Anthropic response was truncated at max_tokens before finishing JSON.")
        content = body["content"][0]["text"]
        usage = body.get("usage", {})
        return content, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)), self.model


class OpenRouterProvider(_BaseHTTPProvider):
    """OpenRouter OpenAI-compatible adapter with ordered free-model fallback and overall deadline."""

    name = "openrouter"

    def __init__(
        self,
        api_key: str,
        model: str = "nvidia/nemotron-3.5-super-vl:free",
        fallback_models: list[str] | None = None,
        overall_timeout_seconds: float = 90.0,
    ) -> None:
        if not api_key:
            raise LLMProviderError("OPENROUTER_API_KEY is required when LLM_PROVIDER=openrouter.")
        super().__init__()
        self.api_key = api_key
        self.model = model
        self.overall_timeout_seconds = overall_timeout_seconds
        self.per_request_timeout_seconds = 35.0
        self._candidates = [model] + [m for m in (fallback_models or []) if m and m != model]

    def _post_openrouter(self, payload: dict, deadline: float) -> httpx.Response:
        timeout = self._remaining_timeout(deadline, cap=self.per_request_timeout_seconds)
        return self._client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/MohdShoeb13/lab-lens",
                "X-Title": "LabLens",
            },
            json=payload,
            timeout=timeout,
        )

    def _call_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        deadline: float,
        max_tokens: int | None = None,
    ) -> tuple[str, int, int, str]:
        last_err = ""
        for candidate in self._candidates:
            if time.monotonic() >= deadline:
                raise LLMProviderError("OpenRouter request exceeded overall deadline.")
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
                resp = self._post_openrouter(payload, deadline)
            except httpx.TransportError as exc:
                last_err = f"{candidate} -> {exc.__class__.__name__}"
                logger.warning("OpenRouter transport error on %s: %s", candidate, exc)
                continue

            # If a model rejects optional parameters (response_format or reasoning), retry once without them
            if resp.status_code == 400 and any(k in resp.text.lower() for k in ("response_format", "reasoning")):
                payload.pop("response_format", None)
                payload.pop("reasoning", None)
                try:
                    resp = self._post_openrouter(payload, deadline)
                except httpx.TransportError as exc:
                    last_err = f"{candidate} -> {exc.__class__.__name__} after param strip"
                    logger.warning("OpenRouter transport error on %s after param strip: %s", candidate, exc)
                    continue

            if resp.status_code in {404, 429, 502, 503, 504}:
                last_err = f"{candidate} -> HTTP {resp.status_code}"
                logger.warning("OpenRouter fallback (%s): HTTP %s %s", candidate, resp.status_code, resp.text[:200])
                continue
            if resp.status_code >= 400:
                logger.warning("OpenRouter API error (%s) %s: %s", candidate, resp.status_code, resp.text[:300])
                raise LLMProviderError(f"OpenRouter API error ({candidate}, HTTP {resp.status_code}).")

            body = resp.json()
            choices = body.get("choices") or []
            if not choices:
                last_err = f"{candidate} -> empty choices"
                continue
            content = choices[0].get("message", {}).get("content") or ""
            if not content.strip():
                last_err = f"{candidate} -> empty message content"
                continue
            used_model = body.get("model") or candidate
            usage = body.get("usage", {})
            return content, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)), used_model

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
