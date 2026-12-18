"""Evaluation harness (offline) and the database usage store."""

from datetime import timedelta
from pathlib import Path

import yaml
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from app.ai.budget import UsageEvent
from app.ai.evals.__main__ import main as evals_main
from app.ai.evals.runner import run_dataset
from app.ai.providers import Usage
from app.ai_usage.models import AIUsageEvent
from app.ai_usage.store import DbUsageStore
from app.core.config import Settings
from app.core.models import utcnow

DATASET = Path(__file__).resolve().parents[1] / "app/ai/evals/datasets/demo_extract.yaml"


def test_demo_dataset_passes_offline(settings: Settings) -> None:
    report = run_dataset(DATASET, settings)
    assert report.total == 5
    assert report.passed == 5, report.summary()
    assert "5/5 passed" in report.summary()


def test_failed_expectation_is_reported(settings: Settings, tmp_path: Path) -> None:
    data = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    data["cases"] = [
        {
            "id": "wrong",
            "input": "산책했어",
            "expect": {"activity": "walk"},
            "fake_output": {"activity": "vet", "duration_minutes": None, "summary": "x"},
        },
        {"id": "broken", "input": "x", "expect": {}, "fake_output": {"activity": "swim"}},
    ]
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    report = run_dataset(path, settings)
    assert report.passed == 0
    wrong, broken = report.results
    assert wrong.mismatches == {"activity": ("walk", "vet")}
    assert broken.error == "ai_output_invalid"
    assert "FAIL wrong: activity: expected 'walk', got 'vet'" in report.summary()


def test_evals_cli_offline() -> None:
    assert evals_main([]) == 0


def test_evals_cli_real_requires_key() -> None:
    assert evals_main(["--real"]) == 2


def test_db_usage_store_sums_this_month(db_engine: Engine) -> None:
    store = DbUsageStore()
    marker = "test_usage_store@v1"
    try:
        for tokens, provider in ((100, "openai"), (50, "openai"), (999, "fake")):
            store.record(
                UsageEvent(
                    prompt_ref=marker,
                    provider=provider,
                    model="gpt-6-luna",
                    usage=Usage(tokens, 0),
                    latency_ms=10,
                    status="ok",
                    estimated_cost_usd=None,
                    request_id=None,
                )
            )
        since = utcnow() - timedelta(minutes=1)
        assert store.tokens_used_since(since) >= 150  # fake calls are not billed
        with Session(db_engine) as session:
            rows = session.scalar(
                select(func.count())
                .select_from(AIUsageEvent)
                .where(AIUsageEvent.prompt_ref == marker)
            )
            assert rows == 3
        assert store.tokens_used_since(utcnow() + timedelta(minutes=1)) == 0
    finally:
        with Session(db_engine) as session:
            session.execute(delete(AIUsageEvent).where(AIUsageEvent.prompt_ref == marker))
            session.commit()
