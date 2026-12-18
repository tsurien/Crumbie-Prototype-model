# 크럼비 백엔드 아키텍처 (프로토타입)

- 기준: 기획서·화면설계서 v2.9 (2026-12-18), 플레이북 `docs/prototype/PLAYBOOK.md`
- 관련 요구사항: NFR-037(구조·설정·문서화), NFR-040(구성 요소 분리), 기획서 6.1
- 요구사항 ID는 기획서·화면설계서 v2.9 기준을 사용한다 (DECISIONS.md D-25).

## 1. 원칙

1. **모듈형 모놀리스.** FastAPI 앱 하나와 워커 프로세스 하나, DB 하나로 구성한다. 도메인은 폴더로 나누고 서로의 `service.py`를 통해서만 호출한다. 마이크로서비스로 나누지 않는다.
2. **LLM은 해석만 하고 저장은 코드가 한다.** LLM은 JSON을 돌려주고, 코드가 Pydantic 스키마와 업무 규칙으로 검증한 뒤 DB에 쓴다. LLM에게 DB나 파일 접근 권한을 주지 않는다 (기획서 6.1).
3. **AI 장애는 AI 기능에서 끝난다.** LLM·OCR·STT·RAG가 죽어도 로그인, 사진첩, 캘린더, 통계, 건강 조회는 정상 동작한다 (NFR-023, NFR-030, NFR-040).
4. **개인 데이터와 지식 데이터를 분리한다.** 개인 기록은 `public` 스키마, RAG 지식은 `knowledge` 스키마에 둔다 (기획서 4.4).
5. **외부 공급자는 인터페이스 뒤에 둔다.** LLM, 임베딩, OCR, STT, 파일 저장소, 메일 모두 `Protocol` 인터페이스와 가짜 구현이 있어서 테스트는 네트워크 없이 돈다.
6. **팀 레포로 옮길 수 있게 만든다.** 폴더 구조와 경로 규칙은 `backend/AGENTS.md`를 그대로 따른다.

## 2. 구성도

```mermaid
flowchart LR
  subgraph Client
    FE[Next.js 프론트엔드<br/>localhost:3000]
  end

  subgraph Backend["FastAPI 앱 (app/)"]
    MW[미들웨어<br/>요청 ID · CORS · 오류 봉투 · 로그 마스킹]
    R[도메인 라우터<br/>/api/v1/*]
    S[도메인 서비스]
    AI[app/ai<br/>LLM · 임베딩 · OCR · STT<br/>가드레일 · 마스킹 · 프롬프트]
  end

  subgraph Worker["워커 (python -m app.worker)"]
    W[작업 폴링 · 주기 작업]
  end

  subgraph Infra
    PG[(PostgreSQL 16<br/>public: 개인 데이터<br/>knowledge: RAG 지식 + pgvector)]
    FS[(파일 저장소<br/>로컬 디스크 → S3)]
    MAIL[메일<br/>개발: Mailpit / 운영: SMTP·SES]
  end

  EXT[(외부 AI 공급자<br/>LLM · 임베딩 · OCR · STT)]

  FE -->|HTTPS, 쿠키 인증| MW --> R --> S
  S --> PG
  S --> FS
  S --> AI
  S -->|jobs 테이블에 작업 등록| PG
  W -->|FOR UPDATE SKIP LOCKED| PG
  W --> S
  W --> MAIL
  AI -->|마스킹된 최소 텍스트만| EXT
```

## 3. 폴더 구조

```
backend/
  app/
    main.py                 # 앱 생성, 미들웨어·예외 처리기·라우터 등록만
    worker.py               # 워커 진입점 (python -m app.worker)
    core/                   # 공용: 도메인 로직 없음
      config.py             # pydantic-settings (local / test / prod)
      db.py                 # 엔진, 세션 의존성, Base, 믹스인
      security.py           # 비밀번호 해시, 토큰, current_user, 소유권 검사
      errors.py             # 오류 봉투, 예외 처리기
      logging.py            # JSON 로그, 요청 ID, 마스킹 필터
      storage.py            # StorageBackend 인터페이스 + LocalDisk / S3
      mail.py               # Mailer 인터페이스 + SMTP(Mailpit)
      jobs.py               # 작업 등록 API (enqueue), 작업 타입 레지스트리
      idempotency.py        # Idempotency-Key 처리
      pagination.py         # 커서 페이지네이션
      timeutil.py           # Asia/Seoul 변환, 상대 날짜 해석
    ai/                     # AI 계층: 도메인 로직 없음
      llm.py                # LLMProvider (구조화 출력, 텍스트) + 실제 어댑터 + FakeProvider
      embeddings.py         # EmbeddingProvider
      ocr.py                # OCRProvider
      stt.py                # STTProvider
      privacy.py            # 외부 전송 전 마스킹 (전화번호·이메일·주소·주민번호)
      guardrails.py         # 사용자 글을 데이터로 감싸기, 인젝션 탐지, 의료 판단 출력 차단
      budget.py             # 사용량·비용 상한
      prompts/              # 버전 붙은 프롬프트 파일
      evals/                # YAML 평가 데이터셋과 실행기
    auth/                   # 가입·로그인·토큰·소셜·계정 연결·알림용 이메일
    pets/
    chat/                   # 대화, 메시지, 의도 분류 라우팅, 대화 상태 머신
    activities/             # 활동, 활동 태그
    photos/                 # 사진, 태그, 공유 링크, 자연어 검색
    health/                 # 몸무게, 건강 메모, 진료 이력, 진단서 처리, 건강 프로필, PDF
    knowledge/              # RAG 적재·검색, 위험 음식·질병 답변, 경고 이벤트
    diaries/                # 다이어리 생성·승인·사진 사본·PDF
    schedules/              # 일정, RRULE, 회차, 캘린더 조회
    stats/                  # 산책·병원·미용 통계 (읽기 전용)
    notifications/          # 인앱 알림, 알림 설정, 메일 발송 큐
    account/                # 회원 탈퇴, 전체 삭제
    scripts/                # seed 등 CLI
  alembic/
  tests/
```

각 도메인 폴더는 `router.py`, `schemas.py`, `service.py`, `models.py`를 가진다 (`backend/AGENTS.md`).

### 계층 규칙

| 계층 | 할 수 있는 것 | 하면 안 되는 것 |
|---|---|---|
| `router.py` | 입력 검증, 의존성(current_user), 서비스 호출, 응답 모델 변환 | DB 쿼리, LLM 호출, 업무 규칙 |
| `service.py` | 업무 규칙, 트랜잭션, 다른 도메인 서비스 호출, `app/ai` 호출, 작업 등록 | 다른 도메인의 `models.py` 직접 수정 |
| `models.py` | SQLAlchemy 모델 | 로직 |
| `app/ai/*` | 외부 AI 호출, 마스킹, 검증·재시도 | DB 접근, 도메인 모델 import |
| `app/core/*` | 공용 인프라 | 도메인 import |

- 의존 방향: `router → service → (models, core, ai)`. `ai`와 `core`는 도메인을 모른다.
- 도메인 간 호출은 상대 도메인의 `service.py` 공개 함수로만 한다. 예: 챗봇의 기록 처리기는 `activities.service.create_activity()`를 호출한다.
- 통계(`stats`)는 다른 도메인 테이블을 읽기만 한다.

## 4. 챗봇 메시지 처리 흐름

`POST /api/v1/conversations/{id}/messages` 한 번의 처리 순서다 (FR-011, FR-012, FR-027, NFR-013, NFR-019).

```mermaid
sequenceDiagram
  autonumber
  participant FE as 프론트엔드
  participant API as chat.router
  participant IK as core.idempotency
  participant CS as chat.service<br/>(상태 머신)
  participant G as ai.guardrails / ai.privacy
  participant LLM as ai.llm
  participant H as 의도별 처리기<br/>(record / schedule / diary / food / disease / document)
  participant D as 도메인 서비스<br/>(activities, health, photos ...)
  participant DB as PostgreSQL

  FE->>API: 메시지 + photo_ids + Idempotency-Key
  API->>API: current_user, 대화 소유권 검사
  API->>IK: 키 조회
  alt 같은 키로 이미 처리됨
    IK-->>FE: 저장된 응답 그대로 반환 (중복 저장 없음)
  end
  API->>CS: handle_message()
  CS->>DB: 사용자 메시지 저장, 대화 상태 조회
  alt 대화 상태 = awaiting_clarification
    CS->>H: 이전 추출 초안 + 사용자 답변으로 재검증
  else 새 입력
    CS->>G: 사용자 글을 데이터 블록으로 감싸기, 식별정보 마스킹
    CS->>LLM: 의도 분류 (구조화 출력 IntentResult)
    LLM-->>CS: JSON
    CS->>CS: Pydantic 검증 (실패 시 오류 피드백 재시도 N회)
    CS->>H: 의도별 처리기로 전달 (복수 의도는 분리)
    H->>LLM: 필드 추출 (구조화 출력 RecordExtraction)
    LLM-->>H: JSON
  end
  H->>H: 업무 규칙 검증 (단일 반려동물, 미래 날짜 금지,<br/>상대 날짜 KST 해석, 단위 없는 몸무게 등)
  alt 필수 값 누락·모호
    H->>DB: 대화 상태 = awaiting_clarification, 추출 초안 저장
    H-->>FE: 필요한 값만 묻는 질문
  else 검증 통과
    H->>D: create_activity() / create_health_note() / ...
    D->>DB: 한 트랜잭션으로 저장 + 멱등 키 응답 저장
    H-->>FE: 저장 결과 카드 (종류, id, 날짜·출처, 수정·삭제 경로)
  end
  note over CS,LLM: LLM 실패·시간 초과 → 재시도 한도 후<br/>"저장 실패, 다시 시도" 응답. 다른 API는 영향 없음
```

- 응답의 "수정 경로"는 URL이 아니라 `{type, id, date}` 참조로 돌려준다. 화면 주소(`/calendar?date=...&item=...`)는 프론트가 만든다 (API_OUTLINE.md 6장).
- 멱등 키 응답 저장과 기록 저장은 **같은 트랜잭션**이다. 커밋 전에 실패하면 둘 다 남지 않아 재시도가 안전하다.
- 위험 음식 섭취 경고는 기록 저장과 독립이다. 처리기는 경고 응답을 먼저 만들고, 저장이 실패해도 경고는 보낸다 (FR-054, NFR-024).

## 5. 결정적 코드와 LLM의 경계

기획서 6.1: LLM은 텍스트 의미 해석, 다이어리 생성, RAG 답변에만 쓴다.

| 처리 | 담당 | 비고 |
|---|---|---|
| 의도 분류 (기록·문서·일정·다이어리·음식 질문/섭취·질병 질문·사진 검색·기타) | **LLM** | 구조화 출력. 명백한 형식 입력(사진만 첨부)은 코드가 먼저 판정 |
| 기록 필드 추출 (유형·날짜 표현·시간대·설명·태그·몸무게 수치·단위) | **LLM** | 원문 표현 그대로 추출. 날짜 계산은 하지 않음 |
| 상대 날짜 → 실제 날짜 ("어제 저녁") | 코드 | `core.timeutil`, Asia/Seoul 기준 |
| 스키마·업무 규칙 검증, 되물을 항목 결정 | 코드 | 몸무게는 단위가 있어야 저장 (기획서 3.1) |
| 중복 제출 방지 | 코드 | Idempotency-Key + 유니크 제약 |
| 음식명/반려동물 이름 충돌 판단 | **LLM** + 코드 | LLM이 주어·목적어를 구분하고, 코드가 반려동물 이름과 대조 |
| 위험 음식·질병 답변 문장 | **LLM** (RAG) | 검색은 코드(벡터+키워드), 근거 없으면 코드가 "근거 없음" 응답 |
| 다이어리 초안·근거 검증 | **LLM** | 원천 기록 조회는 SQL. 문장별 근거 확인도 LLM + 코드 대조 |
| 사진 자연어 검색 조건 해석 | **LLM** | 조건 → 타입 있는 필터. 실제 조회는 SQL |
| 진단서 OCR | OCR 공급자 | LLM 아님 |
| 진단서 구조화 | **LLM** | 마스킹한 최소 텍스트만 전달 |
| 인증·권한·소유권, 반려동물 1마리 제한 | 코드 | |
| 반복 일정 회차 생성, 알림 예약·발송 | 코드 | RRULE |
| 통계 집계 | 코드 | SQL |
| 삭제·탈퇴·임시 파일 정리 | 코드 | 워커 |
| 출력 가드레일 (진단·처방·투약량 문구 차단) | 코드 + 필요 시 LLM 판정 | NFR-020 |

## 6. 백그라운드 작업

### 6.1 필요한 작업

| 작업 | 트리거 | 주기·지연 | 도입 단계 | 요구사항 |
|---|---|---|---|---|
| 임시 파일 정리 (진단서·음성 원본, 파생물) | 처리 완료·실패·취소 시 즉시 + 만료 스윕 | 스윕 10분마다 | 9 (음성은 14) | FR-013, FR-014, FR-015, NFR-005, NFR-007 |
| 진단서 OCR·구조화 | 업로드 | 즉시 | 9 | FR-029 |
| 반복 일정 회차 생성 | 일정 생성·수정 시 + 롤링 윈도 연장 | 매일 1회 | 12 | FR-047 |
| 알림 생성 (회차 → 인앱 알림) | 예약 시각 도달 | 1분마다 | 13 | FR-051 |
| 이메일 발송 (재시도·중복 억제) | 알림 생성 | 1분마다 | 13 | FR-051, NFR-025 |
| 다이어리 생성 (오래 걸릴 때) | 사용자 요청 | 즉시 | 11 | NFR-026 |
| 회원 탈퇴 물리 삭제 (DB + 파일 + 메일 예약 취소) | 탈퇴 확인 | 즉시, 실패 시 재시도 | 16 | FR-059, NFR-010 |
| 만료 데이터 정리 (멱등 키, 만료 토큰, 만료 공유 링크) | — | 매일 1회 | 3 이후 순차 | — |

### 6.2 방식: DB 작업 테이블 + 폴링 워커 (추천)

- `jobs` 테이블(DOMAIN_MODEL.md)에 작업을 넣고, 별도 프로세스 `python -m app.worker`가 `SELECT ... FOR UPDATE SKIP LOCKED`로 하나씩 가져간다.
- 주기 작업은 워커 안의 짧은 루프가 시각을 보고 `jobs`에 넣는다. 같은 주기 작업은 `dedupe_key`(예: `notify-scan:2026-12-15T09:01`) 유니크 제약으로 한 번만 들어간다.
- 상태: `queued → running → succeeded | failed(재시도 대기) | dead`. `attempts`, `max_attempts`, `run_after`(지수 백오프), `last_error`(개인정보 없는 요약)를 둔다.
- 워커가 죽어 `running`에 멈춘 작업은 `locked_until`이 지나면 다시 가져간다.

**고른 이유**
- 새 인프라(Redis, 브로커)가 필요 없다. Postgres 하나로 개발·시연·테스트가 된다.
- 작업이 DB에 남아서 탈퇴 삭제처럼 "실패·재시도·감사 가능"해야 하는 작업에 맞다 (기획서 6.3).
- 작업 등록이 업무 데이터와 **같은 트랜잭션**이다. "일정은 저장됐는데 회차 생성 작업은 안 들어감" 같은 불일치가 없다.
- 워커를 두 개 띄워도 `SKIP LOCKED`와 `dedupe_key`로 중복 실행이 없다 (플레이북 13단계 확인사항).

**대안과 버린 이유**

| 대안 | 문제 |
|---|---|
| APScheduler (메모리 작업 저장소) | 재시작하면 예약이 사라진다. 프로세스 여러 개면 중복 실행된다 |
| APScheduler + SQLAlchemy 작업 저장소 | 주기 실행은 되지만 작업별 재시도·상태·감사 기록은 직접 만들어야 한다. 결국 jobs 테이블과 비슷해진다 |
| FastAPI `BackgroundTasks` | 같은 프로세스에서 응답 뒤에 실행된다. 재시작하면 사라지고 재시도가 없다. 아주 짧은 후처리에만 쓸 수 있다 |
| Celery / RQ / Arq + Redis | 기능은 충분하지만 Redis와 운영 지식이 더 필요하다. 처리량이 문제가 되면 그때 옮긴다 (작업 등록 함수가 `core.jobs` 하나라 교체가 쉽다) |

### 6.3 운영

- 로컬: `docker compose`에 `worker` 서비스를 추가한다 (백엔드와 같은 이미지, 명령만 다름). 9단계에서 추가한다.
- 테스트: 워커 루프를 띄우지 않고 `run_pending_jobs()`를 직접 호출해 결정적으로 검증한다.
- 작업 `payload`에는 id만 넣고 개인정보·원문을 넣지 않는다.

## 7. 데이터 저장

### 7.1 PostgreSQL

| 스키마 | 내용 | 접근 |
|---|---|---|
| `public` | 계정, 반려동물, 대화, 기록, 사진 메타데이터, 건강, 다이어리, 일정, 알림, 작업 | 도메인 서비스 |
| `knowledge` | `knowledge_documents`, `knowledge_chunks`(pgvector) | `knowledge` 도메인만. 개인 데이터 없음 |

- `guidance_events`(위험 음식 경고 이력)는 사용자 id를 가지므로 `knowledge`가 아니라 `public`에 둔다. 탈퇴 시 cascade로 지워져야 하기 때문이다 (DECISIONS.md D-21).
- 마이그레이션: Alembic, 단계마다 1개 (PROTOTYPE_RULES.md).

### 7.2 파일 저장소

`core.storage.StorageBackend` 인터페이스 (`put`, `open`, `delete`, `delete_prefix`, `signed_url`).

| 영역 | 키 형식 | 보존 |
|---|---|---|
| 사진 원본·썸네일 | `photos/{user_id}/{uuid}.{ext}` | 사용자가 삭제할 때까지 |
| 다이어리 사진 사본 | `diary/{user_id}/{uuid}.{ext}` | 다이어리 삭제 시 (FR-042) |
| 임시 문서 (진단서·음성) | `temp/{user_id}/{uuid}` | 처리 직후 삭제, 최대 TTL(기본 1시간) 후 스윕 |
| 생성 PDF | 저장하지 않고 응답으로 스트리밍 | — |

- 키에 사용자 파일명을 쓰지 않는다. `{user_id}` 접두사는 탈퇴 시 `delete_prefix`로 한 번에 지우기 위해서다.
- 파일은 인증된 API나 짧은 서명 URL로만 내려준다. 공유 링크(FR-023, FR-044)는 별도 토큰 경로로 공유 대상 파일만 내려준다.
- 로컬은 `./data/storage` 볼륨, 운영은 S3 (`STORAGE_BACKEND=s3`).

### 7.3 메일

- `core.mail.Mailer` 인터페이스. 개발은 Mailpit(SMTP 1025, 웹 UI 8025), 운영은 SMTP 또는 SES.
- 메일은 직접 보내지 않고 `outbound_emails` 큐에 넣은 뒤 워커가 보낸다. 본문에 반려동물 이름·일정·진료 내용을 넣지 않는다 (NFR-025).
- 알림용 이메일 인증 메일도 같은 큐를 쓴다.

## 8. 관측성과 실패 격리

- 모든 요청에 `X-Request-ID` (받거나 생성). 로그, 오류 응답, 작업 payload의 `request_id`로 이어진다 (NFR-031).
- 로그는 JSON. 이메일·전화번호·토큰·비밀번호 필드는 마스킹 필터가 지운다. AI 호출 로그는 프롬프트 이름·버전, 모델, 지연, 토큰, 비용만 남기고 사용자 원문은 남기지 않는다.
- `/health`(프로세스 생존), `/health/ready`(DB 연결) (NFR-032).
- `app/ai`는 시간 초과·제한 재시도·연속 실패 시 일정 시간 호출 차단(서킷 브레이커 비슷한 방식)을 둔다. 차단 중에는 AI 기능만 "잠시 후 다시" 응답을 준다 (NFR-030).

## 9. 팀 산출물과의 관계

| 팀 작업 (WBS) | 프로토타입에서의 처리 |
|---|---|
| 1.9 아키텍처, 1.10 DB 스키마, 1.11 API (이홍진) | 이 문서와 DOMAIN_MODEL.md, API_OUTLINE.md를 초안으로 공유 |
| 1.13~1.15 에이전트·가드레일 설계 (신영석) | `app/ai`는 교체 가능한 자리로 둔다. 팀이 LangGraph 등을 고르면 `chat.service`의 상태 머신 자리에 끼운다 (DECISIONS.md D-06) |
| 2.6 공통 모듈, 2.7 DB 구축 (성관현) | 1·2단계 결과를 PORTING.md(17단계) 순서로 이식 |
