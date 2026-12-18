"""LLMClient: the only way domain code talks to a language model.

Every call goes through, in order:
1. budget check (monthly tokens) and circuit breaker
2. privacy masking of user text, then wrapping it as data (<user_input>)
3. prompt instructions from a versioned file + the safety rules
4. provider call with bounded retries for transient errors
5. for structured calls: Pydantic validation, retried with the validation error fed back
6. output guard for medical judgement (text calls)
7. usage logging and recording (prompt ref, model, tokens, cost, latency, request id; never
   the user's text)
"""

import json
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from app.ai import guardrails, privacy
from app.ai.budget import (
    CircuitBreaker,
    InMemoryUsageStore,
    UsageEvent,
    UsageStore,
    estimate_cost,
)
from app.ai.errors import (
    AIBudgetExceededError,
    AIConfigurationError,
    AIOutputError,
    AIUnavailableError,
    PermanentProviderError,
    TransientProviderError,
)
from app.ai.prompts import Prompt, load_prompt
from app.ai.providers import FakeProvider, LLMProvider, OpenAIProvider, ProviderRequest, Usage
from app.core.config import Settings, get_settings
from app.core.logging import request_id_var
from app.core.models import utcnow

logger = logging.getLogger(__name__)

Tier = Literal["fast", "main"]


@dataclass(frozen=True)
class CallInfo:
    prompt_ref: str
    model: str
    usage: Usage
    latency_ms: int
    masked: dict[str, int]
    mask_uncertain: bool
    injection: tuple[str, ...]


@dataclass(frozen=True)
class TextResult:
    text: str
    blocked: tuple[str, ...]  # medical-safety violations; text was replaced with a fallback
    info: CallInfo


@dataclass(frozen=True)
class StructuredResult[T: BaseModel]:
    value: T
    info: CallInfo


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema accepted by OpenAI strict structured outputs."""
    try:
        from openai.lib._pydantic import to_strict_json_schema

        return to_strict_json_schema(model)
    except ImportError:  # pragma: no cover - SDK layout changed
        schema = model.model_json_schema()
        schema["additionalProperties"] = False
        return schema


class LLMClient:
    def __init__(
        self,
        provider: LLMProvider,
        settings: Settings,
        usage_store: UsageStore,
        breaker: CircuitBreaker,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.provider = provider
        self.settings = settings
        self.usage_store = usage_store
        self.breaker = breaker
        self._sleep = sleep
        self._clock = clock

    # --- public API -----------------------------------------------------------------------

    def generate_text(
        self,
        prompt: str | Prompt,
        user_text: str,
        *,
        tier: Tier = "main",
        variables: dict[str, object] | None = None,
    ) -> TextResult:
        prompt = self._prompt(prompt)
        request, mask_result, injection = self._build(prompt, user_text, tier, variables, None)
        response, latency = self._call(request, prompt)
        guard = guardrails.check_output(response.text)
        text = response.text if guard.ok else guardrails.MEDICAL_FALLBACK
        if not guard.ok:
            logger.warning(
                "ai output blocked",
                extra={"ai": {"prompt": prompt.ref, "violations": list(guard.violations)}},
            )
        return TextResult(
            text=text,
            blocked=guard.violations,
            info=self._info(prompt, request, response.usage, latency, mask_result, injection),
        )

    def generate_structured[T: BaseModel](
        self,
        prompt: str | Prompt,
        user_text: str,
        output_model: type[T],
        *,
        tier: Tier = "fast",
        variables: dict[str, object] | None = None,
    ) -> StructuredResult[T]:
        prompt = self._prompt(prompt)
        schema = strict_schema(output_model)
        request, mask_result, injection = self._build(prompt, user_text, tier, variables, schema)
        request = ProviderRequest(**{**request.__dict__, "schema_name": output_model.__name__})
        total = Usage()
        latency_total = 0
        last_error = ""
        for attempt in range(self.settings.llm_schema_retries + 1):
            attempt_request = request
            if attempt:
                # Feed the validation error back so the model can correct itself.
                attempt_request = ProviderRequest(
                    **{
                        **request.__dict__,
                        "instructions": request.instructions
                        + "\n\n[이전 응답 오류]\n이전 응답이 스키마에 맞지 않았다. 오류: "
                        + last_error[:500]
                        + "\n스키마에 정확히 맞는 JSON만 다시 출력한다.",
                    }
                )
            response, latency = self._call(attempt_request, prompt)
            total = Usage(
                total.input_tokens + response.usage.input_tokens,
                total.output_tokens + response.usage.output_tokens,
            )
            latency_total += latency
            try:
                value = output_model.model_validate(json.loads(response.text))
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = _short_error(exc)
                logger.warning(
                    "ai structured output invalid",
                    extra={"ai": {"prompt": prompt.ref, "attempt": attempt + 1}},
                )
                continue
            info = self._info(prompt, request, total, latency_total, mask_result, injection)
            return StructuredResult(value=value, info=info)
        raise AIOutputError()

    # --- internals ----------------------------------------------------------------------------

    def _prompt(self, prompt: str | Prompt) -> Prompt:
        return load_prompt(prompt) if isinstance(prompt, str) else prompt

    def _model(self, tier: Tier) -> str:
        return self.settings.llm_model_main if tier == "main" else self.settings.llm_model_fast

    def _build(
        self,
        prompt: Prompt,
        user_text: str,
        tier: Tier,
        variables: dict[str, object] | None,
        schema: dict[str, Any] | None,
    ) -> tuple[ProviderRequest, privacy.MaskResult, tuple[str, ...]]:
        masked = privacy.mask(user_text)
        injection = guardrails.detect_injection(user_text)
        if not injection.ok:
            logger.info(
                "possible prompt injection",
                extra={"ai": {"prompt": prompt.ref, "patterns": list(injection.violations)}},
            )
        instructions = prompt.render(**(variables or {})) + "\n\n" + guardrails.SYSTEM_GUARD
        request = ProviderRequest(
            model=self._model(tier),
            instructions=instructions,
            input_text=guardrails.wrap_user_text(masked.text),
            max_output_tokens=self.settings.llm_max_output_tokens,
            timeout_seconds=self.settings.llm_timeout_seconds,
            json_schema=schema,
            prompt_ref=prompt.ref,
        )
        return request, masked, injection.violations

    def _month_start(self) -> datetime:
        local = utcnow().astimezone(ZoneInfo(self.settings.business_timezone))
        return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _check_budget(self) -> None:
        budget = self.settings.ai_monthly_token_budget
        if self.usage_store.tokens_used_since(self._month_start()) >= budget:
            logger.warning("ai budget exceeded", extra={"ai": {"budget_tokens": budget}})
            raise AIBudgetExceededError()

    def _call(self, request: ProviderRequest, prompt: Prompt) -> tuple[Any, int]:
        self._check_budget()
        if not self.breaker.allow():
            logger.warning("ai circuit open", extra={"ai": {"prompt": prompt.ref}})
            raise AIUnavailableError()

        deadline = self._clock() + self.settings.llm_timeout_seconds * (
            self.settings.llm_transient_retries + 1
        )
        attempts = self.settings.llm_transient_retries + 1
        for attempt in range(attempts):
            started = self._clock()
            try:
                response = self.provider.complete(request)
            except TransientProviderError as exc:
                self.breaker.failure()
                self._record(prompt, request, Usage(), started, "error")
                logger.warning(
                    "ai call failed",
                    extra={"ai": {"prompt": prompt.ref, "attempt": attempt + 1, "error": str(exc)}},
                )
                backoff = min(0.5 * 2**attempt, 4.0) * (0.8 + random.random() * 0.4)  # noqa: S311
                if attempt + 1 >= attempts or self._clock() + backoff >= deadline:
                    raise AIUnavailableError() from exc
                if not self.breaker.allow():
                    raise AIUnavailableError() from exc
                self._sleep(backoff)
                continue
            except PermanentProviderError as exc:
                self._record(prompt, request, Usage(), started, "error")
                logger.error(
                    "ai call rejected", extra={"ai": {"prompt": prompt.ref, "error": str(exc)}}
                )
                raise AIConfigurationError(str(exc)) from exc
            self.breaker.success()
            latency = self._record(prompt, request, response.usage, started, "ok", response.model)
            return response, latency
        raise AIUnavailableError()  # pragma: no cover - loop always returns or raises

    def _record(
        self,
        prompt: Prompt,
        request: ProviderRequest,
        usage: Usage,
        started: float,
        status: str,
        model: str | None = None,
    ) -> int:
        latency_ms = int((self._clock() - started) * 1000)
        model = model or request.model
        cost = estimate_cost(request.model, usage, self.settings.ai_prices)
        event = UsageEvent(
            prompt_ref=prompt.ref,
            provider=self.provider.name,
            model=model,
            usage=usage,
            latency_ms=latency_ms,
            status=status,
            estimated_cost_usd=cost,
            request_id=request_id_var.get(),
        )
        logger.info(
            "ai call",
            extra={
                "ai": {
                    "prompt": prompt.ref,
                    "provider": self.provider.name,
                    "model": model,
                    "status": status,
                    "latency_ms": latency_ms,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "estimated_cost_usd": cost,
                }
            },
        )
        try:
            self.usage_store.record(event)
        except Exception:  # usage bookkeeping must never break the user's request
            logger.exception("ai usage record failed")
        return latency_ms

    def _info(
        self,
        prompt: Prompt,
        request: ProviderRequest,
        usage: Usage,
        latency: int,
        mask_result: privacy.MaskResult,
        injection: tuple[str, ...],
    ) -> CallInfo:
        return CallInfo(
            prompt_ref=prompt.ref,
            model=request.model,
            usage=usage,
            latency_ms=latency,
            masked=mask_result.counts,
            mask_uncertain=mask_result.uncertain,
            injection=injection,
        )


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]
        )
    return f"JSON 형식 오류: {exc}"


# --- wiring ----------------------------------------------------------------------------------


def build_provider(settings: Settings) -> LLMProvider:
    if settings.effective_llm_provider == "openai":
        if settings.openai_api_key is None:
            raise AIConfigurationError("LLM_PROVIDER=openai but OPENAI_API_KEY is empty")
        return OpenAIProvider(
            settings.openai_api_key.get_secret_value(), base_url=settings.openai_base_url
        )
    from app.ai import fake_rules  # offline answers for the chatbot prompts (step 6)

    return FakeProvider(handler=fake_rules.handle)


@lru_cache
def get_llm() -> LLMClient:
    """FastAPI dependency. One client (and circuit breaker) per process."""
    from app.ai_usage.store import DbUsageStore

    settings = get_settings()
    store: UsageStore = DbUsageStore() if settings.app_env != "test" else InMemoryUsageStore()
    breaker = CircuitBreaker(
        settings.llm_circuit_failure_threshold, settings.llm_circuit_cooldown_seconds
    )
    return LLMClient(build_provider(settings), settings, store, breaker)
