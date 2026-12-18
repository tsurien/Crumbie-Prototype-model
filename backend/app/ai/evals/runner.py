"""Tiny evaluation harness: run a YAML dataset of cases against a prompt.

Dataset format (see datasets/demo_extract.yaml):

    prompt: demo_extract            # prompt name (newest version) or name@vN
    output_model: app.ai.demo:DemoExtraction
    tier: fast                      # fast | main
    cases:
      - id: walk_with_duration
        input: "초코랑 30분 산책했어"
        expect: {activity: walk, duration_minutes: 30}   # fields that must match exactly
        fake_output: {activity: walk, duration_minutes: 30, summary: "산책 30분"}

Optional (step 6):
    variables: {pet_name: 초코}     # prompt template values, dataset-wide
    expect keys may be paths: "items.0.type" (list index), "items.#" (list length),
    "intents.has": value that must be in the list.
    A case may set its own `variables:`; they override the dataset-wide ones (step 8,
    multi-turn cases pass the conditions of the earlier turns this way).

Offline (default) each case is answered by its `fake_output`, which tests the harness and the
expectations themselves without network. With --real the configured provider is called.
"""

import importlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.errors import AIError
from app.ai.llm import LLMClient, Tier
from app.ai.providers import FakeProvider, LLMProvider
from app.core.config import Settings


@dataclass
class CaseResult:
    id: str
    passed: bool
    mismatches: dict[str, tuple[Any, Any]] = field(default_factory=dict)  # field: (expected, got)
    error: str | None = None


@dataclass
class EvalReport:
    dataset: str
    prompt: str
    results: list[CaseResult]
    tokens: int = 0

    @property
    def passed(self) -> int:
        return sum(r.passed for r in self.results)

    @property
    def total(self) -> int:
        return len(self.results)

    def summary(self) -> str:
        lines = [f"{self.dataset} ({self.prompt}): {self.passed}/{self.total} passed"]
        for r in self.results:
            if r.passed:
                lines.append(f"  PASS {r.id}")
            elif r.error:
                lines.append(f"  FAIL {r.id}: {r.error}")
            else:
                diffs = ", ".join(
                    f"{k}: expected {e!r}, got {g!r}" for k, (e, g) in r.mismatches.items()
                )
                lines.append(f"  FAIL {r.id}: {diffs}")
        lines.append(f"  tokens used: {self.tokens}")
        return "\n".join(lines)


def _import_model(path: str) -> type[BaseModel]:
    module_name, _, attr = path.partition(":")
    model = getattr(importlib.import_module(module_name), attr)
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        raise TypeError(f"{path} is not a Pydantic model")
    return model


def load_dataset(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("prompt", "output_model", "cases"):
        if key not in data:
            raise ValueError(f"{path}: missing '{key}'")
    ids = [case["id"] for case in data["cases"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate case ids")
    return data


_MISSING = object()


def lookup(data: Any, path: str) -> Any:
    """Resolve "a.0.b" / "a.#" (length) against nested dicts and lists."""
    current = data
    for part in path.split("."):
        if part == "#" and isinstance(current, list):
            return len(current)
        if isinstance(current, list):
            if not part.isdigit() or int(part) >= len(current):
                return _MISSING
            current = current[int(part)]
        elif isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return _MISSING
    return current


def matches(actual: dict[str, Any], path: str, expected: Any) -> tuple[bool, Any]:
    if path.endswith(".has"):
        values = lookup(actual, path[: -len(".has")])
        return isinstance(values, list) and expected in values, values
    got = lookup(actual, path)
    got = None if got is _MISSING else got
    return got == expected, got


def run_dataset(path: Path, settings: Settings, provider: LLMProvider | None = None) -> EvalReport:
    """provider=None runs offline using each case's fake_output."""
    data = load_dataset(path)
    output_model = _import_model(data["output_model"])
    tier: Tier = data.get("tier", "fast")
    prompt_name, _, version = str(data["prompt"]).partition("@")

    from app.ai.prompts import load_prompt

    prompt = load_prompt(prompt_name, version or None)
    variables = data.get("variables") or {}
    store = InMemoryUsageStore()
    offline = provider is None
    fake = FakeProvider()
    client = LLMClient(
        fake if offline else provider,  # type: ignore[arg-type]
        settings.model_copy(update={"llm_schema_retries": 0} if offline else {}),
        store,
        CircuitBreaker(10_000, 1),
        sleep=lambda _: None,
    )

    results: list[CaseResult] = []
    for case in data["cases"]:
        if offline:
            fake.script(case.get("fake_output", {}))
        try:
            got = client.generate_structured(
                prompt,
                case["input"],
                output_model,
                tier=tier,
                variables={**variables, **(case.get("variables") or {})},
            ).value
        except AIError as exc:
            results.append(CaseResult(case["id"], False, error=exc.code))
            continue
        actual = got.model_dump()
        mismatches = {}
        for key, expected in (case.get("expect") or {}).items():
            ok, value = matches(actual, key, expected)
            if not ok:
                mismatches[key] = (expected, value)
        results.append(CaseResult(case["id"], not mismatches, mismatches))
    tokens = sum(event.usage.total for event in store.events)
    return EvalReport(path.name, prompt.ref, results, tokens)
