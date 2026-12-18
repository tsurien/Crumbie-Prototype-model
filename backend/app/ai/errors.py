"""Typed AI failures. Each is an AppError, so it can reach the user as a clear message."""

from app.core.errors import AppError


class AIError(AppError):
    pass


class AIUnavailableError(AIError):
    """Provider down, timed out after retries, or the circuit breaker is open (NFR-030)."""

    def __init__(self) -> None:
        super().__init__(
            503, "ai_unavailable", "AI 응답이 지연되고 있어요. 잠시 후 다시 시도해 주세요."
        )


class AIOutputError(AIError):
    """The model kept returning output that does not fit the expected schema."""

    def __init__(self) -> None:
        super().__init__(
            502,
            "ai_output_invalid",
            "AI가 내용을 정리하지 못했어요. 표현을 바꿔 다시 시도해 주세요.",
        )


class AIBudgetExceededError(AIError):
    def __init__(self) -> None:
        super().__init__(
            429, "ai_budget_exceeded", "이번 달 AI 사용 한도를 넘었어요. 관리자에게 문의해 주세요."
        )


class AIConfigurationError(AIError):
    """Bad API key, unknown model or malformed request: retrying will not help."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            503, "ai_misconfigured", "AI 설정에 문제가 있어요. 관리자에게 문의해 주세요."
        )
        self.detail = detail


# Raised by providers, handled inside LLMClient.
class TransientProviderError(Exception):
    """Timeout, connection error, rate limit or 5xx: worth retrying."""


class PermanentProviderError(Exception):
    """4xx other than rate limit: do not retry."""
