# 프로토타입 진행 현황

- 상태 값: `미착수` / `진행 중` / `완료` / `보류`
- 단계 순서와 프롬프트: `docs/prototype/PLAYBOOK.md`
- 기준 문서: 기획서 v2.9·화면설계서 v2.9 (2026-12-18 개정)
- 요구사항 번호: v2.9 기준 (DECISIONS.md D-25)

| 단계 | 내용 | 주요 요구사항 | 우선순위 | 상태 | 완료일 | pytest 결과 | 비고 |
|---|---|---|---|---|---|---|---|
| 0 | 결정·아키텍처·도메인/ERD/API 초안 (코드 없음) | NFR-037, NFR-040 | 기반 | 완료 | 2026-12-16 | 해당 없음 | OpenAI 확정(D-05·07·09). 나머지 결정은 기본값으로 진행, 팀 합의 항목은 `제안` 유지 |
| 1 | 개발 환경·백엔드 뼈대·공통 모듈 | NFR-002, 029, 031, 032 | 기반 | 완료 | 2026-12-16 | 39 passed | Windows Docker에서 `/health/ready` ok 확인 (포트 8001) |
| 2 | DB 기반 (Base, Alembic, 테스트 DB, 시드) | NFR-012, 014, 015 | 기반 | 완료 | 2026-12-16 | 54 passed | Windows Docker(PG18)에서 `alembic current` → `0001 (head)` 확인 |
| 3 | 이메일 인증·계정·권한 의존성 | FR-001~003, 007, NFR-001, 004, 006 | P0 | 완료 | 2026-12-17 | 98 passed | Windows Docker: Swagger 가입·Authorize·알림 이메일 등록, Mailpit 수신, 확인 코드 검증 |
| 4 | 반려동물 | FR-004, 008 | P0 | 완료 | 2026-12-17 | 156 passed | Windows Docker: Swagger 등록 201 "3세", 두 번째 등록 409 확인 |
| 5 | AI 기반 계층 (LLM 추상화·가드레일·평가 틀) | NFR-008, 016~023, 029, 030 | 기반 | 완료 | 2026-12-17 | 221 passed | Windows Docker: `python -m app.ai.check` 성공 (두 모델 사용 가능, 구조화 출력 정상, 입력 423/출력 60 토큰, 2.5초) |
| 6 | 챗봇·의도 분류·기록 자동 저장 | FR-010~012, 018, 024~027 | P0 | 완료 | 2026-12-17 | 332 passed | 중간발표(12.30) 핵심. Windows Docker 시연·실제 AI 평가 확인 완료 (12-17) |
| 7 | 파일 저장소·사진첩 | FR-015~017, 019~023, 064, 065 | P0/P1 | 완료 | 2026-12-17 | 384 passed, 1 skipped | 백엔드만 (프론트는 S7-13). Windows Docker 시연(SETUP 7.6절)은 대협 확인 대기 |
| 8 | 대화 이력·사진 자연어/연속 검색 | FR-060~063, 066, NFR-005 | P1 | 완료 | 2026-12-17 | 417 passed, 1 skipped | 백엔드만 (FR-063은 프론트 몫). Windows Docker 시연(SETUP 7.7절)·실제 AI 평가는 대협 확인 대기 |
| 9 | 건강관리·진단서 OCR·건강 PDF | FR-013, 028~037 | P0 | 완료 | 2026-12-17 | 504 passed, 1 skipped | OCR은 데모용, 몸무게 하루 1건 덮어쓰기(S9-10) |
| 10 | RAG (위험 음식·일반 질병) | FR-053~055, NFR-020~024 | P0 | 완료 | 2026-12-17 | 531 passed | 섭취 문장 건강 메모 저장(S10-10), 지식 자료는 시연용 |
| 11 | 다이어리 생성·승인·PDF | FR-038~044, 067 | P0/P1 | 완료 | 2026-12-18 | 559 passed | 저장·초안·사진 사본·선택 공유·PDF 연결. 카카오 전용 SDK는 후속 논의 |
| 12 | 캘린더·반복 일정·통계 | FR-045~050, 056 | P0 | 완료 | 2026-12-17 | 504 passed, 1 skipped | 홈 요약 API 포함 |
| 13 | 알림 (인앱·이메일·기본 시각) | FR-051, 052, 058, 068, NFR-025 | P0/P1 | 완료 | 2026-12-18 | 548 passed, 1 skipped | 기본 당일 06:00 KST, 로컬 Mailpit 검증; 실제 Gmail 발신 설정은 사용자 준비 필요 |
| 14 | 음성 입력 (STT) | FR-014 | P0 | 진행 중 | 2026-12-18 | 변경 후 타깃 테스트 미실행 | 최대 30초·전사문 확인 후 전송은 구현. 발화 중 실시간 전사는 기술 검증·선정 대기 |
| 15 | Google·카카오 로그인 | FR-005~007 | P0 | 미착수 | | | 화면은 UI 목업, OAuth·Supabase 연결 미구현 |
| 16 | 회원 탈퇴·전체 삭제 | FR-059, NFR-003, 010 | P1 | 미착수 | | | |
| 17 | 마감: 회귀·성능·백업·문서 검증·팀 레포 이식 계획 | NFR-033~039 | 마감 | 미착수 | | | |

## 0단계 기록

- 산출물: `ARCHITECTURE.md`, `DECISIONS.md`, `DOMAIN_MODEL.md`, `API_OUTLINE.md`, 이 파일, `docs/SETUP.md` 1절, 루트 `.gitattributes`
- 결정: OpenAI 사용 확정. 나머지는 기본값으로 진행하고 팀 합의가 필요한 항목(D-01, D-02, D-03, D-06)은 `제안` 상태로 둔다
- 이후 단계로 넘기는 TODO
  - 기획서 6.3 목록에 없는 테이블 추가 제안 (auth_sessions, email_verifications, idempotency_keys, share_links, health_profiles, outbound_emails) 팀 공유
  - 6단계 기록 처리기는 활동만 저장하고, 건강 메모·몸무게 저장은 9단계에서 연결 (FR-012 일부는 9단계에서 완성)
  - 기획서·화면설계서 v2.9를 기준으로 요구사항 번호 일치 확인

## 1단계 기록

- 요구사항: NFR-002(로그 마스킹·오류에 내부 정보 미노출), NFR-029(오류 응답 형식), NFR-031(요청 ID 추적), NFR-032(헬스 체크)
- 산출물: `docker-compose.yml`(postgres·mailpit·backend·frontend), `.env.example`, `backend/app/core/{config,db,errors,logging}.py`, `backend/app/health/router.py`, `backend/app/main.py`, `backend/app/scripts/export_openapi.py`, `backend/pyproject.toml`(ruff·pytest), 테스트 6개 파일, `docs/api/openapi.json`, `docs/SETUP.md` 2·3·4·6·14절
- 검증 (Claude 작업 환경, Linux)
  - `pytest`: 39 passed (Python 3.12.3, 3.13 모두). Postgres 16 로컬 서버 사용
  - `ruff check .`, `ruff format --check .`: 통과
  - `uvicorn` 실제 실행: `/health/ready` 200, 404 오류 봉투, JSON 접근 로그에 request_id 확인
  - `docker compose config`: 통과
- 알려진 공백
  - Windows Docker 확인 완료 (2026-12-16): 팀 저장소 컨테이너가 8000·3000을 써서 `.env`에서 `BACKEND_PORT=8001`, `FRONTEND_PORT=3001`로 바꾼 뒤 `GET /health/ready` → `{"status":"ok","checks":{"db":"ok"}}`
  - compose 이미지 이름을 팀 이미지와 겹치지 않게 `crumbie-proto-backend:local`, `crumbie-proto-frontend:local`로 변경
  - 테스트는 Postgres 16에서 돌렸다. compose·CI는 Postgres 18 이미지. 1단계 코드는 `SELECT 1`만 써서 차이 없음
  - 프로토타입 검증은 변경한 범위에 한정한다. 전체 테스트 스위트는 반복 실행하지 않는다.
- 다음 단계로 넘기는 TODO
  - 2단계: SQLAlchemy Base·믹스인, Alembic, 트랜잭션 롤백 테스트 픽스처 (지금 `db_engine` 픽스처를 확장)
  - 3단계: `core/mail.py` (SMTP 설정 키는 `.env.example`에 이미 있음)

## 2단계 기록

- 요구사항: NFR-012·014·015의 기반 (소유권 FK cascade, 참조 무결성 규칙, 제약 이름 규칙). 실제 테이블은 3단계부터
- 산출물: `backend/app/core/models.py`(Base·믹스인), `app/models.py`(모델 등록), `app/core/migrations.py`, `app/core/db_admin.py`, `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/0001_extensions_and_knowledge_schema.py`, `app/scripts/seed.py`, `app/scripts/reset_db.py`, `tests/test_db.py`, `tests/test_scripts.py`, `tests/conftest.py`(DB 재생성·롤백), Dockerfile(컨테이너 시작 시 마이그레이션), SETUP.md 5절
- 검증 (Claude 작업 환경, Linux, Python 3.12, Postgres 16 + pgvector)
  - `pytest`: 54 passed, 연속 2회 실행 동일
  - `ruff check .`, `ruff format --check .`: 통과
  - `alembic upgrade head` → `downgrade base` → `upgrade head`, `alembic check`, 변경 없는 autogenerate(파일 안 만듦), 임시 모델로 autogenerate(제약 이름 규칙·시간대 컬럼·ruff 후처리 확인 후 삭제)
  - `python -m app.scripts.seed`, `python -m app.scripts.reset_db` (`--yes` 없을 때 거부, 있을 때 초기화)
- 알려진 공백
  - Windows Docker(Postgres 18)에서 컨테이너 시작 시 마이그레이션 자동 적용 확인 완료 (2026-12-16, `0001 (head)`)
- 다음 단계로 넘기는 TODO
  - 3단계 마이그레이션은 `--rev-id 0002`. 새 도메인 models를 `app/models.py`에 import
  - 3단계 시드: 데모 계정 (`SEEDERS`에 등록)

## 3단계 기록

- 요구사항: FR-001(이메일 가입·비밀번호 확인), FR-002(로그인·로그아웃·세션 종료), FR-003(계정 정보·비밀번호·로그인 이메일 변경, 소셜 연결·탈퇴 제외), FR-007(알림용 이메일 등록·확인 부분), NFR-001(소유권 헬퍼 404), NFR-004(비인증 차단), NFR-006(비밀번호 확인값 미저장·강도 표시 없음), NFR-003(이메일·비밀번호 변경 시 현재 비밀번호 재확인)
- 산출물
  - 테이블 (마이그레이션 `0002_step_3_users_and_auth`): `users`, `auth_identities`, `auth_sessions`, `email_verifications`, `login_failures`
  - 코드: `app/auth/{models,schemas,service,router,seed}.py`, `app/core/security.py`, `app/core/mail.py`, 설정 키 추가(`config.py`, `.env.example`)
  - API: `POST /api/v1/auth/{signup,login,logout,refresh}`, `GET /api/v1/me`, `PUT /api/v1/me/{login-email,password,notification-email}`, `POST /api/v1/me/notification-email/verify`, `DELETE /api/v1/me/notification-email`
  - 시드: 데모 계정 (`DEMO_USER_PASSWORD` 있을 때만)
  - 문서: SETUP.md 2·5·6·7·14절, DECISIONS.md S3-01~11·D-19·Q-01·Q-15 확정
- 검증 (Claude 작업 환경, Linux, Python 3.12, Postgres 16 + pgvector)
  - `pytest`: 92 passed (가입·로그인·중복·잘못된 비밀번호·만료·위조 토큰·로그아웃 후 재사용 차단·리프레시 회전과 재사용 탐지·CSRF·쿠키 속성·로그인 잠금과 해제·비밀번호 확인값 미저장·알림 이메일 흐름·메일 실패 롤백·소유권 404·사용자 삭제 cascade)
  - `ruff check .`, `ruff format --check .`, `alembic downgrade base` → `upgrade head`, `alembic check`: 통과
  - 실제 서버 + 임시 SMTP 서버: 가입 → 알림 이메일 등록 → 메일 수신 → 로그아웃 → 같은 토큰 401. 서버 로그에 비밀번호·이메일 주소 없음
- 알려진 공백
  - Windows Docker + Mailpit 메일 수신·확인 완료 (2026-12-17). 401은 토큰 붙여넣기 실수로 추정, Bearer 중복·따옴표 허용으로 해결
  - 검증 오류 `details[].message`는 Pydantic 영문 문구 그대로다. 사용자에게 보일 문구는 `error.message`(한국어)를 쓴다
  - IP 기준 요청 제한 없음 (이메일 기준 잠금만)
  - 프론트 알림 이메일 확인 페이지(`/account/verify-email`) 없음. 팀 프론트 작업 범위
- 다음 단계로 넘기는 TODO
  - 4단계: `Me.pet_id` 채우기, 모든 반려동물 API는 `CurrentPrincipal` + `get_owned_or_404` 사용, 반려동물 등록 시 `users.pet_registered_at` 기록
  - 13단계: 메일 발송을 `outbound_emails` 큐로 옮기기 (S3-09 재검토)
  - 15단계: 카카오·구글 `auth_identities` 연결, `GET/DELETE /me/identities`
  - 16단계: 탈퇴 시 `users.status=deleting`, `login_blocked_at` 설정 → 기존 토큰 즉시 차단은 이미 `get_principal`이 처리
- 2026-12-17 추가: Windows Swagger에서 Authorize 후에도 401이 난다는 보고. 401 거절 이유를 로그에 남기도록 수정(`auth rejected`, reason: missing_token / invalid_token / token_expired / session_not_found / session_revoked / session_expired / user_inactive, 토큰 값은 남기지 않음). Bearer 헤더의 `Bearer` 중복·따옴표를 허용. 테스트 98 passed

## 4단계 기록

- 요구사항: FR-004(계정당 1마리), FR-008(이름·종류·나이 필수, 생년월일 선택, 나이와 생년월일 일관성, 기준일 저장), NFR-015(등록 이력 `users.pet_registered_at`), NFR-001(다른 사용자 반려동물 404)
- 산출물
  - 테이블 (마이그레이션 `0003_step_4_pets`): `pets` (`UNIQUE(user_id)`, CHECK: 종류·단위·상태·나이 범위·이름 길이)
  - 코드: `app/pets/{models,schemas,service,router,age,seed}.py`, `app/core/timeutil.py`(KST 오늘), `/me`의 `pet_id` 채움
  - API: `GET/POST /api/v1/pets`, `GET/PATCH /api/v1/pets/{pet_id}` (삭제 없음)
  - 시드: 데모 반려동물 "초코"
  - 문서: SETUP.md 5.4·6·7.3절, DECISIONS.md S3-12·S4-01~08·Q-06·Q-07 확정
- 검증 (Claude 작업 환경, Linux, Python 3.12, Postgres 16 + pgvector)
  - `pytest`: 156 passed (나이 계산 경계: 31일생·2월 29일생·12개월 전환·KST 자정 / 등록·조회·수정 / 필수값·범위·미래 생년월일·불일치 / 두 번째 등록 409 / 스레드 2개 동시 등록 → 1개만 성공 / 다른 사용자 404 / P2 필드·삭제 API 없음 / 사용자 삭제 시 cascade / 시드 계정 로그인)
  - `ruff`, `alembic upgrade`·`check`: 통과
  - 실제 서버: 시드 → 데모 계정 로그인 → 반려동물 조회 "3세" → 두 번째 등록 409
- 발견·수정한 버그: 3단계 데모 계정 기본 이메일 `demo@crumbie.local`이 이메일 검사에서 거절돼 로그인 불가 → `demo@example.com` (S3-12)
- 알려진 공백
  - Windows Docker 확인 완료 (2026-12-17): 등록 201, 두 번째 409. 크롬 자동 번역이 켜진 Swagger는 응답 코드·헤더가 이전 요청 값으로 남아 보일 수 있음 (번역 끄기)
  - 프로필 사진 업로드는 7단계
- 다음 단계로 넘기는 TODO
  - 이후 모든 개인 테이블은 `OwnedByPetMixin` 사용, 조회는 `get_owned_or_404` + pet 소유 확인
  - 9단계 `health_profiles`는 `pets`와 1:1

## 5단계 기록

- 요구사항: NFR-008(외부 전송 전 마스킹), NFR-020·022(의료 판단 차단, 최소 정보 전송), NFR-026(비용 한도), NFR-029·030(제한된 재시도·실패 격리), NFR-031(요청 ID 포함 AI 호출 로그)
- 산출물
  - `app/ai/`: `llm.py`(LLMClient), `providers.py`(OpenAI·가짜), `budget.py`(예산·서킷 브레이커), `privacy.py`, `guardrails.py`, `prompts/`(`demo_extract@v1`), `embeddings.py`·`ocr.py`·`stt.py`(인터페이스+가짜), `errors.py`, `demo.py`, `check.py`(실제 연결 확인), `evals/`(평가 도구, `demo_extract.yaml`)
  - `app/ai_usage/`: `ai_usage_events` 표 (마이그레이션 `0004`), DB 사용량 저장소
  - 설정: `LLM_*`, `OPENAI_*`, `AI_MONTHLY_TOKEN_BUDGET`, `AI_PRICES` (`.env.example`)
  - 문서: SETUP.md 8·6·14절, DECISIONS.md S5-01~11
- 검증 (Claude 작업 환경, Linux, Python 3.12, Postgres 16 + pgvector)
  - `pytest`: 221 passed (구조화 출력·오류 피드백 재시도·포기, 일시 오류 재시도·횟수 제한, 영구 오류 즉시 실패, 서킷 열림·쉼·시험 호출, 서킷이 열려도 health 정상, 월 예산 차단, 사용량 기록·로그에 원문 없음, 전화번호 가림·`<user_input>` 감싸기·안전 규칙 포함, 인젝션 보고, 의료 문구 교체, 한국어 개인정보 가림 10가지, OpenAI 요청 형식(`store=False`, strict 스키마)·HTTP 오류 분류(가짜 HTTP 서버), 평가 도구, DB 사용량 합계)
  - `ruff`, `alembic upgrade`·`check`, `python -m app.ai.evals` 5/5
- 발견·수정한 것
  - 마스킹이 날짜(`2026-12-09`)를 긴 숫자로 보고 "불확실" 표시 → 날짜 제외
  - 의료 문구 패턴 보강 ("투약량은 하루 2회 5mg", "췌장염일 가능성")
  - openai 3.x가 설치한 `httpx2` 때문에 3단계 쿠키 테스트 실패 → 테스트에서 Cookie 헤더 직접 전송 (S5-09)
  - (Windows Docker에서 발견) `providers.py`가 테스트 전용 패키지 `httpx`를 불러와서 운영 이미지에서 `ModuleNotFoundError` → 제거. 이후 단계부터 **운영용 requirements.txt만 설치한 환경에서 모든 모듈 import 확인**을 검증에 추가
- 알려진 공백
  - 실제 OpenAI 호출·모델 이름 확인 완료 (2026-12-17, Windows Docker)
  - 서킷 브레이커는 프로세스 단위 (백엔드 컨테이너 1개 전제)
  - 임베딩·OCR·STT 실제 연결은 10·9·14단계
- 다음 단계로 넘기는 TODO
  - 6단계: 의도 분류·기록 추출 프롬프트(`intent_classify@v1`, `record_extract@v1`)와 평가 데이터 10개 이상, `info.injection`·`info.mask_uncertain` 처리 정책

## 6단계 기록

- 요구사항: FR-010(시작 안내·범위 밖 안내), FR-011(의도 분류, 복수 의도 분리, 정보 질문은 저장 안 함), FR-012(명확한 기록 자동 저장·모호한 값만 확인, 건강 진술 부분은 9단계), FR-018(글에서 태그 추출), FR-024(활동 등록·수정·삭제), FR-025(재시도 중복 방지), FR-026(시간대 미입력 유지), FR-027(저장 결과·수정 경로), NFR-011(활동일·게시일 구분, 날짜 출처), NFR-013(멱등 키·원자적 저장), NFR-019(스키마·업무 규칙 검증 후 저장), NFR-029(실패 시 저장 없음·같은 키 재시도)
- 산출물
  - 테이블 (마이그레이션 `0005_step_6_chat_and_activities`): `conversations`(state, pending_payload), `messages`, `idempotency_keys`, `activities`(`UNIQUE(source_message_id, item_index)`), `activity_tags`
  - 코드: `app/chat/{models,schemas,ai_schemas,context,service,record,notices,router,seed}.py`, `app/activities/{models,schemas,service,router}.py`, `app/core/{idempotency,pagination,dates_ko}.py`, `core/timeutil.py`(`get_now`), `app/ai/fake_rules.py`, 평가 도구 경로 기대값·변수 지원
  - 프롬프트: `intent_classify@v1`, `record_extract@v1`
  - 평가 데이터: `intent_classify.yaml` 14개, `record_extract.yaml` 14개
  - API: `POST /api/v1/conversations`, `GET /api/v1/conversations/{id}`, `GET /api/v1/conversations/{id}/messages`, `POST /api/v1/conversations/{id}/messages`(IK), `POST /api/v1/conversations/{id}/actions`(IK), `GET /api/v1/pets/{pet_id}/activities`, `GET·PATCH·DELETE /api/v1/pets/{pet_id}/activities/{id}`
  - 시드: 데모 대화 1개 + 활동 3개 (`demo_chat`)
  - 문서: SETUP.md 5.4·6·7.5·8.2·8.4·14절, DECISIONS.md S6-01~17, `docs/api/openapi.json`
- 검증 (Claude 작업 환경, Linux, Python 3.13, Postgres 16 + pgvector)
  - `pytest`: 332 passed (명확한 기록·KST 어제·UTC 자정 이후 경계·시각→시간대 / 날짜 없음=게시일 / 복수 활동 / 건강 진술 미저장 / 기타 의도 "준비 중"·저장 없음 / 유형 되묻기→버튼·글 답 / 모호·미래 날짜 되묻기→2번 실패 시 종료 / 기록 안 함 / 같은 키 재전송 1건·다른 내용 409·처리 중 409·5분 지난 키 재사용 / LLM 장애 503·형식 오류 502 후 저장 없음·같은 키 재시도 성공 / 다른 사용자 404 / 대화 삭제해도 활동 유지 / 프롬프트에 개인정보 가림 / 한국어 날짜 해석 단위 테스트 / 시드)
  - `ruff check .`, `ruff format --check .`, `alembic downgrade base` → `upgrade head`, `alembic check`, `python -m app.ai.evals` (오프라인 33/33)
  - 운영용 `requirements.txt`만 설치한 환경에서 `app` 전체 모듈 import 확인
  - 실제 서버(가짜 AI): 가입 → 반려동물 → 대화 → "어제 저녁에 공원에서 30분 산책했어" 저장(12-16, evening) → 같은 키 재전송 `idempotent-replayed: true`, 1건 유지 → "다녀왔어" 되묻기 → 버튼 `type:vet` 저장 → 음식 질문 "준비 중". 서버 로그에 사용자 글 없음
- 알려진 공백
  - Windows Docker 시연 확인 (2026-12-17, 대협): 같은 키 재전송 → 같은 응답 재생, "다녀왔어" → 되묻기, 버튼 `type:walk` → 저장·idle, 기록 목록 조회 정상
  - 실제 AI 평가 (2026-12-17, Windows Docker `--real`): intent_classify 14/14, record_extract 13/14. 실패 1건(other_activity)은 모델이 사용자 말 "주말에"를 그대로 복사한 것을 기대값 "주말"이 불합격 처리한 채점 기준 문제. 날짜 해석(`resolve_date`)은 둘 다 모호로 같게 처리하므로 기대값을 "주말에"로 고침 (프롬프트 v1은 그대로)
  - 증상·투약·몸무게는 저장하지 않고 안내만 (9단계)
  - (7단계에서 해결) 사진 첨부 400, 활동 `photo_ids` 빈 배열
  - 글로 답할 때 새 기록을 말해도 질문에 대한 답으로 해석한다. 다른 이야기를 하려면 "기록 안 함" 버튼을 먼저 누른다
  - 만료된 멱등 키는 같은 키가 다시 올 때만 지워진다. 주기 정리는 13단계 워커에서 `idempotency.purge_expired()` 호출
  - 처리 중에는 대화 행을 잠근 채 LLM을 부른다 (같은 대화 동시 요청은 순서대로 처리). 대화별 요청이 몰리는 구조가 아니라서 그대로 둔다
  - 태그 순서는 사용자가 보낸 순서가 아니라 저장 순서
- 다음 단계로 넘기는 TODO
  - 7단계: (2026-12-17 완료) `photo_ids` 받기, 활동↔사진 연결, PATCH `update_linked_photos`, 400 제거
  - 8단계: (2026-12-17 완료) 대화 목록·제목 수정·삭제 API, 사진 검색 의도 연결
  - 9단계: 건강 진술 처리기(`health_notes`, `weight_measurements`, 단위 없는 몸무게 되묻기), `document` 의도 연결
  - 10단계: `food_question`·`food_intake`·`disease_question` 처리기 (섭취 경고는 기록 저장과 독립)
  - 11·12단계: `diary`·`schedule` 의도 연결. 통계는 `activities.type IN ('walk','vet','grooming')`만
  - 팀 공유: 카드 모양(S6-16), 활동 유형 `other`(S6-01), 멱등 키 필수(D-18)를 이홍진·신영석과 맞추기

## 7단계 기록

- 산출물: `app/core/storage.py`(StorageBackend·LocalDiskStorage·S3 껍데기·서명 URL), `app/core/images.py`(검증·EXIF 제거·썸네일), `app/photos/{models,schemas,service,router}.py`, 마이그레이션 `0006`(photos, photo_tags, share_links, attachments), 채팅 `photo_ids` 연결, 활동 응답 `photo_ids`·PATCH `update_linked_photos`, 의존성 pillow 13.0.0·python-multipart 0.0.34, Docker 볼륨 `storage`
- 문서: SETUP.md 6·7.6·9·14절, DECISIONS.md S7-01~14, API_OUTLINE.md 2.9·2.10, `docs/api/openapi.json`(28 paths)
- 검증 (Claude 작업 환경, Linux, Python 3.13, Postgres 16 + pgvector)
  - `pytest`: 384 passed, 1 skipped (이미지 아닌 파일·확장자 위장 거절 / 깨진 사진·용량·해상도 한도 / GPS·기기 태그 제거와 촬영시각 보존 / 회전 반영 / 여러 장 중 하나 실패 시 전부 취소·파일 정리 / 같은 키 재전송 1건 / 날짜 기본값·직접 입력 / 목록 필터·커서 / 남의 사진·남의 반려동물 404 / 서명 URL 위조·만료·로그인 토큰 재사용 거절 / 코멘트·태그 수정이 활동에 영향 없음 / 날짜 변경 409 확인 → 활동일 같이·따로 / 활동 연결·해제 / 활동 삭제해도 사진 유지 / 사진 삭제 시 파일·공유 링크 정리 / 공유 링크 공개 항목·만료·해제·해시 저장 / 채팅: 사진만·글과 함께·질문 대기 중 사진·남의 사진 404·재전송 / 저장소 키·경로 탈출 방지). 건너뛴 1개는 11단계 다이어리 사본 유지 테스트 자리
  - `ruff check .`, `ruff format --check .`, `alembic downgrade base` → `upgrade head`, `alembic check`, `alembic current` = 0006 (head)
  - 운영용 `requirements.txt`만 설치한 환경에서 `app` 전체 모듈 import 74개 확인
  - 실제 서버: GPS·촬영시각 든 JPEG 업로드 → 응답 `taken_at` 보존, 서명 주소로 받은 파일에 EXIF 없음, 이름만 `.jpg`인 텍스트 415, 같은 키 재전송 `idempotent-replayed: true`, 서버 로그에 코멘트·이메일 없음
- 알려진 공백
  - **Windows Docker에서 SETUP 7.6절 시연 순서 확인 필요** (대협). 먼저 `docker compose up --build -d`
  - **프론트는 연결하지 않음** (S7-13). 프론트의 로그인·반려동물·사진 화면이 전부 목업이라 별도 작업. **8단계가 끝나면 "프론트 연결 단계"를 넣을지 대협에게 먼저 묻는다**
  - HEIC·GIF 업로드 불가 (S7-02). 필요하면 `pillow-heif` 추가
  - 업로드 요청 전체 크기 상한은 서버 앞단(프록시) 몫. 앱은 파일당 10MB·한 번에 10장만 검사한다
  - 주인 없는 파일(서버가 도중에 꺼져 남은 것) 정리 작업 없음 (S7-09)
  - 공개 공유 조회(`/public/shares/{token}`)에 호출 횟수 제한 없음
  - 반려동물 `profile_photo_url`은 아직 항상 null (7단계 요구사항 범위 밖)
  - 시드 데이터에 사진 없음 (S7-14). 사진 검색은 8단계
  - 카카오톡 공유 버튼·`/share/{token}` 화면은 프론트 몫. 백엔드는 링크 생성·공개 조회·해제만 제공
- 다음 단계로 넘기는 TODO
  - 8단계: 사진 검색은 `photos`의 `activity_date`·`comment`·`photo_tags`·연결 활동 설명을 SQL로 검색(이미지 인식 없음). 삭제된 사진은 `result_photo_ids`에서 제외
  - 9단계: 진단서 임시 파일은 `StorageArea.TEMP`, 처리 후 즉시 삭제 (`attachments.temp_document_id` 자리 있음)
  - 11단계: 다이어리 사진은 `StorageArea.DIARY`에 **별도 파일 사본**으로 저장하고, 건너뛴 테스트 `test_deleting_photo_keeps_diary_copy`를 실제 테스트로 바꾼다. `share_links.diary_id`에 FK 추가
  - 13단계: 주인 없는 파일·만료된 공유 링크 정리 작업
  - 16단계: 탈퇴 때 `storage.delete_prefix`로 `photos/`·`diary/`·`temp/`의 `{user_id}/` 삭제
  - 팀 공유: 서명 이미지 URL(S7-04), 업로드 후 `photo_ids`로 보내는 흐름(S7-05), 공유 링크 공개 항목(S7-10)을 이홍진·신영석과 맞추기

## 8단계 기록

- 산출물: 대화 목록·제목 수정·삭제 API(`GET/PATCH/DELETE /conversations`), 사진 검색(`app/photos/search.py` SQL 검색, `app/chat/photo_search.py` 조건 변경 적용·대화별 상태), 마이그레이션 `0007`(`pg_trgm` 확장, `photo_search_states`, 한글 검색용 트라이그램 인덱스 5개), 프롬프트 `photo_search@v1`·`intent_classify@v2`, 평가 데이터셋 `photo_search.yaml`(13건)과 `intent_classify.yaml` 이어 말 4건 추가(18건), 평가 실행기에 사례별 `variables`
- 문서: SETUP.md 7.7절(시연 순서), DECISIONS.md S8-01~07, API_OUTLINE.md 2.6(검색 결과 카드·`photo_search` 상태), `docs/api/openapi.json`
- 검증 (Claude 작업 환경, Linux, Python 3.13, Postgres 16)
  - `pytest`: 417 passed, 1 skipped (대화 목록 최신순·페이지·남의 대화 제외·빈 대화 숨김 / 제목 수정 한도 / **대화 삭제 후 활동·사진·연결 유지**, 검색 상태 삭제, 남의 대화 404 / 조건 적용: 추가·기간 교체·빼기·통째 지우기·처음부터·잘못된 날짜·단어 수 제한 / SQL 검색: 코멘트·태그·연결 활동 설명·태그 일치, **메타데이터에 없으면 결과 없음**, 기간·활동 유형·단어 AND 결합, LIKE 특수문자, 남의 사진 제외 / 채팅 3턴 "작년 여름 바다" → "그중 산책한 날만" → "태그 빼고", 대화 다시 열기 복원, 새 대화는 빈 상태, **삭제된 사진 제외**, 결과 없음 안내, 조건 없으면 되묻기, 검색 중임을 분류기에 전달)
  - `ruff check`, `ruff format --check`, `alembic downgrade base` → `upgrade head`, `alembic check` = 0007 (head), 운영용 requirements만 설치한 환경에서 전체 모듈 import
  - 오프라인 평가: `photo_search.yaml` 13/13, `intent_classify.yaml` 18/18, `record_extract.yaml` 14/14
- 알려진 공백
  - **Windows Docker에서 SETUP 7.7절 시연과 실제 AI 평가(`python -m app.ai.evals intent_classify.yaml photo_search.yaml --real`) 확인 필요** (대협). 먼저 `docker compose up --build -d`
  - **검색은 글자 포함 방식**: "바다"는 "바다에서"를 찾지만 "바닷가"는 못 찾는다 (S8-02). 실제 사용에서 아쉬우면 단어 변형 확장이나 임베딩 검색을 검토
  - 기간 계산은 AI가 한다 (S8-03). 실제 AI 평가에서 계절·"지난달" 사례를 꼭 확인
  - 검색 결과 카드는 최대 60장, 카드에 남은 사진 id는 나중에 지워진 사진일 수 있다 (S8-07)
  - 검색 중인 대화에서는 분류기에 "검색 중" 신호를 주므로 이어 말이 잘 잡히지만, 검색 중에 일부러 전혀 다른 질문을 하면 분류가 틀릴 수 있다 (평가 사례 `new_record_while_searching_is_record`)
  - 대화 목록에는 메시지를 한 번이라도 보낸 대화만 나온다 (S8-06)
  - FR-063(챗봇 사이드바 접기)은 프론트 요구사항이라 백엔드 작업 없음
- 다음 단계로 넘기는 TODO
  - **프론트 연결 단계를 넣을지 대협에게 먼저 묻는다** (8단계가 끝났으므로 지금이 그 시점): 프론트의 로그인·반려동물·사진·챗봇 화면이 전부 목업이라 `app/_mock/data.ts`를 API로 바꾸는 별도 작업이 된다
  - 9단계: 진단서 임시 파일·건강 기록·PDF (`StorageArea.TEMP`, 처리 후 즉시 삭제)
  - 11단계: `diary` 의도 연결. 다이어리 사진 사본과 `share_links.diary_id` FK
  - 팀 공유: `search_result` 카드 모양, `ConversationOut.photo_search`, 의도 분류에 "검색 중" 변수가 생긴 점(`intent_classify@v2`)을 이홍진·신영석과 맞추기

## 프론트 연결 기록 (2026-12-17)

- 완료: 로그인·가입·로그아웃, 내 계정(이메일·비밀번호), 반려동물 등록·수정, 챗봇(대화 목록·이름 변경·삭제·전송·사진 첨부·질문 버튼·검색 결과·저장 카드 수정/삭제), 사진첩(목록·올리기·상세 수정·활동 연결/해제·삭제·공유 링크), `/share/{token}`
- 방식: `/api/*`를 프론트가 백엔드로 넘김 (DECISIONS F-01~F-06). 새 의존성 없음
- 검증: `tsc` 통과, `npm run build` 통과, 헤드리스 브라우저로 가입→반려동물→사진 올리기·수정·공유→챗봇 검색·기록·질문 버튼→로그아웃 통과
- 아직 목업: 홈·다이어리·건강·캘린더·통계·알림, 반려동물 상태 변경·삭제, 회원 탈퇴, 음성·진단서
- 확인 필요(대협): Docker에서 SETUP 7.8절 순서대로 한 번
- 다음: 9단계(진단서·건강 기록) 백엔드 → 건강 화면 연결


## 9·12단계 백엔드 + 프론트 연결 기록 (2026-12-17)

- 완료
  - 9단계: 몸무게·건강 메모·진료 이력 CRUD, 건강 프로필, 진단서 임시 처리(올리기→가리기→확인→추출→승인/취소, 원본 즉시 삭제), 건강 PDF, 챗봇 건강 진술·진단서 첨부 (DECISIONS S9-01~09)
  - S9-10: 반려동물별 몸무게는 하루 한 건으로 유지하고, 같은 날 새로 입력하거나 수정으로 날짜가 겹치면 기존 값을 대체한다. 기존 중복은 마이그레이션 0012에서 최신 한 건만 남긴다.
  - 12단계: 일정(반복 포함)·회차·완료/건너뜀·활동 연결, 캘린더 월 조회, 통계(주·월·5주 추세), 챗봇 일정 등록 (S12-01~06)
  - 사진 검색 프롬프트 v2 (S8-08), 마이그레이션 0008~0010
  - 프론트: 건강·캘린더·통계·홈 + 챗봇 진단서 첨부와 새 카드 연결 (F-07). 알림·다이어리만 목업
- 검증 (Claude 작업 환경)
  - `pytest`: 504 passed, 1 skipped, `ruff` 통과, `alembic check` 변경 없음, 오프라인 평가 통과
  - `tsc`, `npm run build` 통과. 헤드리스 브라우저: 가입→챗봇(몸무게·산책·일정·증상·진단서)→진단서 검토·승인→건강(수정·프로필·삭제·PDF)→캘린더(완료·되돌리기·수정)→통계·홈, 콘솔·API 오류 없음
  - PDF를 그림으로 렌더해 한글·그래프 확인
- 알려진 공백
  - **확인 필요(대협)**: SETUP 7.9절 순서로 건강 한 번, 일정 한 번 (이미지 재빌드 필요). 새 Dockerfile(글꼴)은 이 환경에서 빌드해 보지 못했다
  - **OCR은 데모용 가짜** (S9-02). 실제 어댑터 전에는 진단서 내용이 항상 샘플
  - 실제 AI 평가 미실행: `health_extract`, `medical_extract`, `photo_search`, `schedule_extract` (`python -m app.ai.evals <파일> --real`)
  - 알림은 저장만 되고 나가지 않음 (13단계)
- 다음: 대협 확인 후 11단계(다이어리) 또는 10단계(RAG)

## 10단계 RAG (2026-12-17)
- 완료: 지식 테이블(`knowledge` 스키마, 마이그레이션 0011) + 적재 CLI(출처·허락·검수 없으면 거부) + 샘플 16개, 종 필터·이름 일치·벡터 검색, `rag_extract@v1`, 음식 질문/섭취 경고/질병 정보/진단 거절, 섭취 사건 중복 방지, 프론트 답변·경고 카드(출처·기준일), 건강 PDF 버튼 "내려받는 중" 표시
- S10-10: 섭취를 분명히 말한 경우 사용자 원문을 건강 메모로 저장한다. 섭취가 불확실하거나 섭취하지 않은 경우, 단순 언급·질문은 저장하지 않으며 지식 본문은 저장하지 않는다.
- 검증: `pytest` 531 통과, ruff·`alembic check` 깨끗, 프론트 `tsc`·`npm run build` 통과, 브라우저 e2e 통과, 오프라인 평가 `rag_extract` 16건 통과
- 후속 변경 검증(인수인계 당시): S9-10 적용 후 전체 `pytest` 532 passed, 1 skipped. S10-10 적용 후 `tests/test_rag.py` 30 passed이며 전체 테스트는 재실행하지 않았다.
- 최신 전체 테스트: `pytest -q` 532 passed, 1 skipped, 2 warnings (별도 임시 테스트 DB 사용). 건너뛴 테스트는 11단계 다이어리 사진 사본 검증이다.
- 한계: 샘플 자료는 시연용(실제 검수 자료 아님, S10-07). 가짜 AI는 단순 규칙이라 "기침하는데 켄넬코프 맞아?" 같은 문장에서 질병 이름을 못 뽑는다(실제 AI는 가능). 실제 AI 평가(`python -m app.ai.evals rag_extract.yaml --real`) 미실행
- 다음: 11단계(다이어리) 또는 13단계(알림, 섭취 사건 알림 포함)

## 내 계정·반려동물 관리 이동 (2026-12-18)
- 요구사항: FR-003, FR-008, FR-057.
- 사이드바의 환경설정과 기존 경로를 없애고, 내 계정에서 반려동물 관리(`/account/pets`)로 이동한다. 회원가입 직후와 반려동물 미등록 안내도 새 경로로 연결한다.
- 상태 변경과 영구 삭제 목업은 P2까지 숨긴다. 반려동물 등록·수정의 기존 API 연결은 유지한다.
- 검증: 프론트 `npm run build` 통과. 검증용 격리 환경에서 실행했다.

## API 문서 그룹 구분 (2026-12-18)
- Swagger에서 서버 상태 확인과 반려동물 건강관리 API를 별도 그룹으로 표시한다. API 주소·동작과 나머지 스키마는 유지했다.
- 검증: 백엔드 `pytest -q` 532 passed, 1 skipped, 2 warnings; `ruff check`와 `ruff format --check` 통과, `alembic check`에서 새 마이그레이션 없음. 프로토타입 `/health/ready` 정상.

## 챗봇 사진 첨부 표시 복원 (2026-12-18)
- 요구사항: FR-016, FR-025.
- 사진 선택값을 복사한 뒤 파일 입력을 초기화하고, 전송 전 첨부 개수·파일명·미리보기를 표시한다. 여러 장 중 일부를 뺄 수 있다.
- 전송 실패 후 같은 사진과 메시지로 다시 보낼 때만 기존 요청 키를 재사용한다.
- 검증: 지연된 상태 갱신, 사진 추가·제거와 재시도 조건 확인. 프론트 `npm run build` 통과; 사용자 화면 자동 조작은 하지 않았다.


## 13단계 알림·대화 보완 (2026-12-18)
- FR-051·052·058·068, NFR-025: 일정별 인앱 알림·읽음 수·설정, 검증된 주소로만 메일 발송, 중복 억제·발송 중지·재시도, 위험 음식 신규 사건 알림을 구현했다. 일정 당일 오전 6시(KST) 고정이며 사용자 시각 선택은 없다.
- 이메일 확인·인앱 화면을 API에 연결하고 워커를 프로토타입에 적용했다. SMTP는 로컬 Mailpit으로 제한했다. 실제 Gmail 발신 계정과 수신 테스트는 사용자의 설정 이후에만 가능하다. 설정은 SETUP 11절 참조.
- 챗봇 답변과 정보 카드의 동일 문구를 중복 표시하지 않고, 기존 대화도 출력 시 정리한다. 사진만 저장한 카드의 수정은 사진 상세 수정으로 연결했다.
- 직전 단일 활동 뒤 시간만 보충하면 새 활동·일정 대신 원래 활동에 반영한다. 오전·오후가 모호하면 다시 묻는다. 이미 중복 저장된 사용자의 기록은 변경하지 않았다.
- 검증: 격리 DB의 전체 `pytest -q` **548 passed, 1 skipped, 2 warnings**, `ruff check`·`ruff format --check` 통과, `npm run build` 통과, `alembic check` 변경 없음. 외부망이 없는 Mailpit에서 이메일 확인·발송·민감정보 배제·중복 방지 확인. 실행 중 백엔드 `/health/ready` ok, DB 버전 0013, 알림 워커 실행.
- 참고: 진단서 만료 테스트의 고정 요청 시각과 DB 실제 시각 불일치를 해소해 실행 날짜에 관계없이 검증한다. 건너뛴 테스트는 미구현인 11단계 다이어리 사진 사본 기능이다.


## 11단계 다이어리 (2026-12-18)

- 요구사항: FR-038~044·067, NFR-016·026. 홈과 다이어리의 예시 데이터를 제거하고 확정 다이어리 목록을 API에 연결했다. 수정·삭제는 DB에 저장되며 새로고침해도 유지된다.
- 챗봇 또는 직접 기간·주제를 선택해 초안을 만들고 확인·수정한 뒤 저장한다. 미완성·실패 초안은 별도 영역에서 다시 열거나 삭제한다. 확정 활동·건강 기록·승인 진료와 사진 정보만 사용하며 미승인 문서와 RAG는 제외한다.
- 대규모 요청 확인, 월별 분할·근거 검증과 처리 한도를 적용했다. 워커가 비동기 처리하며 사진 후보는 승인 시 별도 사본으로 보관한다. 원본 변경이 기존 본문을 바꾸지 않는다.
- 저장한 다이어리의 선택 공유·해제, 링크 만료, 다이어리 삭제 시 링크 무효화, PDF를 지원한다. 링크 복사와 기기 공유 메뉴를 제공하며 카카오 전용 SDK는 미연동이다. 초안 자동 만료 및 저장소 정리 재처리는 팀 논의가 필요하다.
- 검증: 격리된 PostgreSQL의 전체 `pytest -q` **559 passed, 2 warnings**; `ruff check`·`ruff format --check` 통과; `alembic check`에 모델 차이 없음; 프런트 `npm run build` 통과. 별도 임시 DB와 오프라인 AI에서 독립 워커의 생성 → 승인 → 삭제 검증 통과. 실제 사용자 기록과 외부 AI는 이 검증에서 사용하지 않았다.
- 적용: 프로토타입 백엔드 `/health/ready` 정상, DB `0014 (head)`, 프런트 200·healthy, 다이어리 워커 실행. 실제 모델을 통한 생성 내용의 품질과 카카오 앱 연동은 별도 확인이 필요하다.
- 다음: 14단계 음성 입력, 15단계 구글·카카오 로그인과 계정 연결.


## 14단계 음성 입력 (2026-12-18)

- FR-014·NFR-005: 최대 30초 녹음, 전사문 확인·수정, 명시적 전송을 연결했다. 전사만으로는 대화 메시지나 활동을 만들지 않는다. 권한 거부·전사 실패와 취소 시 글 입력을 지원한다. 발화 중 실시간 전사는 미구현이다.
- `POST /api/v1/voice-transcriptions`는 최대 10MB·30초 PCM WAV를 메모리에서 검증해 OpenAI `gpt-transcribe`에 전송한다. 음성·전사문은 서버 파일·DB·캐시에 보관하지 않고, 중복 요청에는 전사문을 재전송하지 않는다.
- 검증: 사용자 요청에 따라 변경 범위 `pytest -q tests/test_voice.py` **5 passed, 1 warning** 및 추가 취소 검사 **1 passed**, 변경 파일 Ruff 통과, 프런트 `npm run build` 통과. 격리 DB와 가짜 공급자로 전사 전후 기록·실패·권한·형식·중복 방지를 확인했다. 실제 OpenAI 모델 접근 및 합성 한국어 음성 전사도 확인했다. 전체 pytest는 이번 요청에 따라 재실행하지 않았다.
- 적용: 백엔드 `/health/ready` 정상, 챗봇 200, 음성 API와 기존 다이어리·알림 워커 정상. 실제 사용자 브라우저에서 마이크 권한과 음질은 아직 시험하지 않았다.
- 다음: 15단계 구글·카카오 로그인과 계정 연결. 외부 음성 처리와 비용 정책은 `TEAM_DISCUSSION.md` 참조.


## 다이어리 사진 선택·공유 화면 보완 (2026-12-18)

- 기획서 3.3·FR-039의 다이어리 사진 1~2장 기준은 유지한다. 초안에서 기간 내 사진을 직접 선택할 수 있도록 추천 외 사진 목록과 추가 페이지를 연결했다. 서버는 사진 소유자·반려동물·기간 및 최대 2장을 검증한다.
- 저장된 다이어리의 공유 링크와 PDF 버튼을 나란히 배치하고 공유 관리를 해당 버튼에서 여는 방식으로 변경했다. 목록 주제 태그가 가로로 늘어나지 않게 했다.
- 사진만 올리면 활동이나 일정이 자동으로 생기지 않는 기획, 여러 활동과 사진 연결 정책을 팀 논의 메모에 남겼다. 기존 확정 다이어리와 사진 데이터는 변경하지 않았다.
- 검증: 사용자 요청대로 변경 관련 pytest **3 passed**, 변경 파일 Ruff 및 프런트 `npm run build` 통과. 전체 테스트는 실행하지 않았다.


## 화면설계서 v2.9 반영 (2026-12-18)

- 기준 문서와 최신 목업을 팀 자료에서 프로토타입 `docs/planning/`·`docs/design/`로 복사했다. 이전 버전의 로그인·환경설정·반려동물 화면 이미지 10개와 불필요한 CI·속성 파일을 프로토타입에서 정리했다.
- 화면·API 반영: 라이트 테마 기본값, 반려동물 입양일·나이 표시 규칙, 공유 내용 미리보기와 링크 7일 고정, 일정 당일 오전 6시 알림 고정, 건강 PDF 기간·기록 건수 모달, Google·카카오 로그인 목업을 반영했다.
- 건강 프로필: “중성화함” 단독 발화는 프로필로 저장하고 건강 메모로 중복 저장하지 않도록 했다. 프로토타입 DB의 유일한 고양이 중성화 메모와 일치하는 프로필도 `yes`로 정정했다.
- 음성 입력은 30초 제한과 확인 후 전송을 유지한다. 발화 중 실시간 전사는 아직 없으므로 14단계를 진행 중으로 표시하고 기술 검증 항목을 `TEAM_DISCUSSION.md`에 기록했다.
- 확인: 프론트 Docker 빌드 성공(Next.js·TypeScript), `GET /health/ready` 200(`db: ok`), 프론트 `/health` 200, DB `0015 (head)`, 고양이 프로필 중성화 `yes` 확인.
- pytest 타깃 검사는 추가했으나 실행하지 못했다. 현재 백엔드 이미지에는 pytest 실행기와 모듈이 없다. 전체 테스트 스위트는 실행하지 않았다.
- 남은 작업: 15단계 실제 Google·카카오 OAuth 및 Supabase 연결, 실시간 STT 방식·공급자 선택, Kakao 전용 공유 SDK 연동.
