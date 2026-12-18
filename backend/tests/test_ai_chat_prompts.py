"""Chatbot prompts, output schemas, eval datasets and offline fake rules (step 6)."""

from pathlib import Path

import pytest

from app.ai import fake_rules
from app.ai.evals.runner import lookup, matches, run_dataset
from app.ai.llm import build_provider, strict_schema
from app.ai.prompts import load_prompt
from app.ai.providers import ProviderRequest
from app.chat.ai_schemas import (
    INTENTS,
    HealthExtraction,
    IntentResult,
    MedicalExtraction,
    PhotoSearchEdit,
    RecordExtraction,
)
from app.core.config import Settings

DATASETS = Path(__file__).resolve().parents[1] / "app" / "ai" / "evals" / "datasets"


@pytest.mark.parametrize(("name", "version"), [("intent_classify", "v2"), ("record_extract", "v1")])
def test_prompts_render_with_pet_name(name: str, version: str) -> None:
    prompt = load_prompt(name)
    assert prompt.version == version
    assert '"초코"' in prompt.render(pet_name="초코", search_active="아니오")


def test_photo_search_prompt_v2_resets_on_new_requests() -> None:
    prompt = load_prompt("photo_search")
    assert prompt.version == "v2"
    text = prompt.render(pet_name="초코", today="2026-12-17", weekday="목요일", current="{}")
    assert '"초코"' in text
    assert "새 검색" in text and "reset을 true" in text


@pytest.mark.parametrize("model", [IntentResult, RecordExtraction, PhotoSearchEdit])
def test_output_schemas_are_strict_compatible(model: type) -> None:
    schema = strict_schema(model)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


@pytest.mark.parametrize(
    "dataset", ["intent_classify.yaml", "record_extract.yaml", "photo_search.yaml"]
)
def test_step6_datasets_pass_offline_with_enough_cases(settings: Settings, dataset: str) -> None:
    report = run_dataset(DATASETS / dataset, settings)
    assert report.total >= 10
    assert report.passed == report.total, report.summary()


@pytest.mark.parametrize("dataset", ["health_extract.yaml", "medical_extract.yaml"])
def test_step9_datasets_pass_offline(settings: Settings, dataset: str) -> None:
    report = run_dataset(DATASETS / dataset, settings)
    assert report.total >= 8
    assert report.passed == report.total, report.summary()


@pytest.mark.parametrize("model", [HealthExtraction, MedicalExtraction])
def test_step9_schemas_are_strict_compatible(model: type) -> None:
    schema = strict_schema(model)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_lookup_paths() -> None:
    data = {"items": [{"type": "walk", "tags": ["공원"]}], "intents": ["record"]}
    assert lookup(data, "items.#") == 1
    assert lookup(data, "items.0.type") == "walk"
    assert matches(data, "items.0.tags.has", "공원") == (True, ["공원"])
    assert matches(data, "items.1.type", "vet") == (False, None)
    assert matches(data, "intents.has", "diary")[0] is False


def _request(prompt_ref: str, text: str) -> ProviderRequest:
    return ProviderRequest(
        model="m",
        instructions="",
        input_text=f"<user_input>\n{text}\n</user_input>",
        max_output_tokens=10,
        timeout_seconds=1,
        prompt_ref=prompt_ref,
    )


def test_fake_rules_answer_chat_prompts() -> None:
    import json

    intent = json.loads(fake_rules.handle(_request("intent_classify@v1", "어제 산책했어")) or "")
    assert intent == {"intents": ["record"]}
    assert all(i in INTENTS for i in intent["intents"])
    record = RecordExtraction.model_validate_json(
        fake_rules.handle(_request("record_extract@v1", "어제 저녁에 공원에서 산책했어")) or ""
    )
    (item,) = record.items
    assert (item.type, item.date_expression, item.time_expression) == ("walk", "어제", "저녁")
    assert item.tags == ["공원"]
    assert fake_rules.handle(_request("demo_extract@v1", "x")) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("포도 먹어도 돼?", ["food_question"]),
        ("다음 주 병원 예약 알려줘", ["schedule"]),
        ("안녕", ["other"]),
        ("진단서 정리해줘", ["document"]),
    ],
)
def test_fake_intent_rules(text: str, expected: list[str]) -> None:
    assert fake_rules.intent_classify(text)["intents"] == expected


def test_offline_provider_uses_fake_rules(settings: Settings) -> None:
    provider = build_provider(settings.model_copy(update={"openai_api_key": None}))
    response = provider.complete(_request("intent_classify@v1", "미용했어"))
    assert IntentResult.model_validate_json(response.text).intents == ["record"]
