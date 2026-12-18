"""Usage accounting, monthly token budget and a simple circuit breaker (NFR-026, NFR-030)."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.ai.providers import Usage


@dataclass(frozen=True)
class UsageEvent:
    prompt_ref: str
    provider: str
    model: str
    usage: Usage
    latency_ms: int
    status: str  # ok | error | schema_retry | blocked
    estimated_cost_usd: float | None
    request_id: str | None


class UsageStore(Protocol):
    def record(self, event: UsageEvent) -> None: ...

    def tokens_used_since(self, since: datetime) -> int: ...


@dataclass
class InMemoryUsageStore:
    events: list[UsageEvent] = field(default_factory=list)

    def record(self, event: UsageEvent) -> None:
        self.events.append(event)

    def tokens_used_since(self, since: datetime) -> int:
        return sum(event.usage.total for event in self.events)


def estimate_cost(model: str, usage: Usage, prices: dict[str, dict[str, float]]) -> float | None:
    """USD estimate from configured per-1M-token prices; None when the model has no price."""
    price = prices.get(model)
    if not price:
        return None
    return round(
        usage.input_tokens / 1_000_000 * price.get("input", 0)
        + usage.output_tokens / 1_000_000 * price.get("output", 0),
        6,
    )


class CircuitBreaker:
    """Open after N consecutive failures; reject calls until the cooldown passes.

    After the cooldown one trial call is allowed (half-open). Success closes the circuit,
    failure opens it again. Per process; good enough for a single API container.
    """

    def __init__(
        self,
        failure_threshold: int,
        cooldown_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._is_open()

    def _is_open(self) -> bool:
        if self._opened_at is None:
            return False
        return self._clock() - self._opened_at < self._cooldown

    def allow(self) -> bool:
        with self._lock:
            return not self._is_open()

    def success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._opened_at = self._clock()
