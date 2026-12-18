"""Check the real AI connection with your OPENAI_API_KEY (costs a few hundred tokens).

python -m app.ai.check
docker compose exec backend python -m app.ai.check
"""

import sys

from app.ai.budget import CircuitBreaker
from app.ai.demo import DemoExtraction
from app.ai.errors import AIError
from app.ai.llm import LLMClient, build_provider
from app.ai.providers import OpenAIProvider
from app.ai_usage.store import DbUsageStore
from app.core.config import get_settings


def main() -> int:
    settings = get_settings()
    if settings.effective_llm_provider != "openai":
        print(
            "OPENAI_API_KEY가 비어 있어 가짜 AI를 쓰는 중입니다. .env에 키를 넣고 다시 실행하세요."
        )
        return 2
    provider = build_provider(settings)
    assert isinstance(provider, OpenAIProvider)  # noqa: S101

    ok = True
    for tier, model in (("fast", settings.llm_model_fast), ("main", settings.llm_model_main)):
        try:
            provider._client.models.retrieve(model)
            print(f"[모델] {tier}: {model} 사용 가능")
        except Exception as exc:
            ok = False
            print(
                f"[모델] {tier}: {model} 확인 실패 ({type(exc).__name__}). "
                f".env의 LLM_MODEL_{tier.upper()}를 확인하세요."
            )
    if not ok:
        return 1

    client = LLMClient(
        provider,
        settings,
        DbUsageStore(),
        CircuitBreaker(
            settings.llm_circuit_failure_threshold, settings.llm_circuit_cooldown_seconds
        ),
    )
    try:
        result = client.generate_structured(
            "demo_extract", "초코랑 공원에서 30분 산책했어", DemoExtraction
        )
    except AIError as exc:
        print(f"[호출] 실패: {exc.code} {getattr(exc, 'detail', '')}")
        return 1
    print(f"[호출] 성공: {result.value.model_dump()}")
    print(
        f"[사용량] 입력 {result.info.usage.input_tokens} / "
        f"출력 {result.info.usage.output_tokens} 토큰, {result.info.latency_ms}ms"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
