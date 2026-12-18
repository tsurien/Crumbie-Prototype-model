# backend 지침 (FastAPI)

루트 `AGENTS.md`의 공통 규칙을 먼저 따르고, 아래는 `backend/` 작업에만 적용한다.

## 실행·검사

```bash
cd backend
python -m venv .venv && .venv\Scripts\activate   # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload    # http://localhost:8000/docs
pytest -q                        # 작업 완료 전 반드시 통과
```

## 폴더 구조

기능(도메인) 단위로 나눠서, 담당자끼리 같은 파일을 건드리지 않게 한다.

```
app/
  main.py            # 앱 생성, 라우터 등록만 (공용 파일 — 라우터 등록 한 줄 추가 외 수정 금지)
  core/              # 설정, DB 세션, 인증·권한 의존성 (공용)
  <domain>/          # 예: diary/, photos/, health/, chat/
    router.py        # APIRouter, 엔드포인트
    schemas.py       # Pydantic 요청·응답 모델 (= API 계약)
    service.py       # 비즈니스 로직
    models.py        # DB 모델
tests/
  test_<domain>.py
```

- 새 도메인을 만들면 `main.py`에는 `app.include_router(...)` 한 줄만 추가한다.
- 다른 도메인의 `service.py`·`models.py`를 직접 수정하지 않는다. 필요한 기능은 그 담당자에게 요청한다.

## 코드 규칙

- 라우터는 `APIRouter(prefix="/api/v1/<리소스>", tags=["<도메인>"])`로 만든다.
- 모든 엔드포인트에 `response_model`(또는 반환 타입)을 Pydantic 모델로 명시한다.
- 라우터는 얇게: 입력 검증과 응답 변환만 하고, 로직은 `service.py`에 둔다.
- 타입 힌트를 모든 함수에 단다.
- 에러는 `HTTPException`과 명확한 status code로 반환한다 (400 입력 오류, 403 권한 없음, 404 없음, 409 충돌).
- 로그인 검사와 계정 소유자 검사(NFR-001, NFR-004)는 `core/`의 공용 의존성으로 처리하고, 각 도메인에서 따로 구현하지 않는다.
- LLM 호출, RAG 같은 AI 로직은 인증·CRUD와 분리한다 (기획서 6.1: LLM이 꼭 필요한 단계만 분리).
- 로그에 개인정보, 진단서 내용, 비밀값을 남기지 않는다.

## DB·마이그레이션

- 스키마 변경(모델·마이그레이션)은 **공용 영역**이다. 팀장과 합의하고, 한 PR에 마이그레이션 1개만 둔다.
- 마이그레이션을 만들기 전에 최신 `dev`를 rebase해서 마이그레이션 순서가 갈라지지 않게 한다.

## 테스트

- 새 엔드포인트마다 `tests/test_<domain>.py`에 정상 케이스와, 권한·입력 오류 케이스를 최소 1개씩 추가한다.
- `fastapi.testclient.TestClient`를 쓴다 (`tests/test_main.py` 참고).
- 외부 API(LLM 등)는 테스트에서 mock 처리한다. 테스트가 네트워크나 실제 키에 의존하면 안 된다.

## 의존성

- `requirements.txt`, `requirements-dev.txt`는 공용 파일이다. 새 패키지가 필요하면 이유와 함께 제안하고, 버전을 고정(`==`)한다.
