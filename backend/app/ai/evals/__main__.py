"""Run evaluation datasets.

python -m app.ai.evals                       # all datasets, offline (fake outputs)
python -m app.ai.evals demo_extract.yaml     # one dataset
python -m app.ai.evals --real                # call the configured provider (costs tokens)
"""

import argparse
import sys
from pathlib import Path

from app.ai.evals.runner import run_dataset
from app.ai.llm import build_provider
from app.core.config import get_settings

DATASETS = Path(__file__).resolve().parent / "datasets"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI 평가 데이터셋 실행")
    parser.add_argument("datasets", nargs="*", help="datasets/ 안의 파일 이름 (기본: 전부)")
    parser.add_argument("--real", action="store_true", help="실제 AI 호출 (토큰 비용 발생)")
    args = parser.parse_args(argv)

    settings = get_settings()
    provider = None
    if args.real:
        if settings.effective_llm_provider != "openai":
            print("--real은 OPENAI_API_KEY가 설정돼 있어야 합니다.")
            return 2
        provider = build_provider(settings)

    paths = [DATASETS / name for name in args.datasets] or sorted(DATASETS.glob("*.yaml"))
    failed = 0
    for path in paths:
        report = run_dataset(path, settings, provider)
        print(report.summary())
        failed += report.total - report.passed
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
