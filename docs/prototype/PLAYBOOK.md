# 크럼비 백엔드 프로토타입 플레이북 (P1까지)

- 작업 폴더: `C:\Planning\test` (팀 저장소와 분리된 프로토타입; 팀 자료는 읽기 전용 기준 문서로 사용)
- 사용법: 새 채팅에서 이 폴더를 연결 → 단계 순서대로 **프롬프트** 블록을 그대로 붙여넣기 → Claude가 계획을 보여주면 검토 후 OK → 구현 후 **확인사항**을 직접 체크.
- 공통 규칙은 `docs/prototype/PROTOTYPE_RULES.md`에 있다 (관련 테스트, SETUP.md·DECISIONS.md·PROGRESS.md 갱신).
- 한 채팅에 한 단계씩 진행하는 걸 권장한다. 단계가 길어지면 새 채팅에서 "Continue step N. Read docs/prototype/PROGRESS.md first."로 이어간다.

## 전체 순서

| 단계 | 내용 | 주요 요구사항 | 우선순위 |
|---|---|---|---|
| 0 | 결정·아키텍처·도메인/ERD/API 초안 (코드 없음) | NFR-037, NFR-040 | 기반 |
| 1 | 개발 환경·백엔드 뼈대·공통 모듈 | NFR-002, 029, 031, 032 | 기반 |
| 2 | DB 기반 (Base, Alembic, 테스트 DB, 시드) | NFR-012, 014, 015 | 기반 |
| 3 | 이메일 인증·계정·권한 의존성 | FR-001~003, 007, NFR-001, 004, 006 | P0 |
| 4 | 반려동물 | FR-004, 008 | P0 |
| 5 | AI 기반 계층 (LLM 추상화·가드레일·평가 틀) | NFR-008, 016~023, 029, 030 | 기반 |
| 6 | 챗봇·의도 분류·기록 자동 저장 ← 중간발표 핵심 | FR-010~012, 018, 024~027 | P0 |
| 7 | 파일 저장소·사진첩 | FR-015~017, 019~023, 064, 065 | P0/P1 |
| 8 | 대화 이력·사진 자연어/연속 검색 | FR-060~063, 066, NFR-005 | P1 |
| 9 | 건강관리·진단서 OCR·건강 PDF | FR-013, 028~037 | P0 |
| 10 | RAG (위험 음식·일반 질병) | FR-053~055, NFR-020~024 | P0 |
| 11 | 다이어리 생성·승인·PDF | FR-038~044, 067 | P0/P1 |
| 12 | 캘린더·반복 일정·통계 | FR-045~050, 056 | P0 |
| 13 | 알림 (인앱·이메일·기본 시각) | FR-051, 052, 058, 068 | P0/P1 |
| 14 | 음성 입력 (STT) | FR-014 | P0 |
| 15 | 카카오·구글 로그인, 계정 연결 | FR-005~007 | P0 |
| 16 | 회원 탈퇴·전체 삭제 | FR-059, NFR-003, 010 | P1 |
| 17 | 마감: 회귀·성능·백업·문서 검증·팀 레포 이식 계획 | NFR-033~039 | 마감 |

> 15(소셜 로그인)를 뒤로 뺀 이유: 카카오·구글 개발자 콘솔 앱 등록, 리다이렉트 URI 같은 외부 설정이 필요해서 다른 기능을 막지 않게 하려는 것. 중간발표에 소셜 로그인이 필요하면 6 다음으로 당긴다.

---

## 0. 결정·아키텍처·설계 초안 (코드 없음)

**사전 준비 (직접):** Docker Desktop과 Python 3.12 설치를 확인한다. LLM API 키를 쓸 제공자를 정해 둔다 (없으면 가짜 제공자로 먼저 진행 가능).

**프롬프트**
```
Step 0 of docs/prototype/PLAYBOOK.md. No application code in this step.

2. Read docs/planning/크럼비_팀헬퍼_프로젝트기획서_요구사항포함.md, docs/planning/WBS.md, docs/design/크럼비_화면설계서.md, backend/AGENTS.md and frontend/app/_mock/*.ts.
3. Create docs/prototype/ARCHITECTURE.md (Korean) covering:
   - Modular monolith layout: FastAPI app, app/core, app/<domain>, app/ai (LLM, embeddings, OCR, STT providers behind interfaces), background worker, Postgres (+pgvector in a separate `knowledge` schema), file storage interface, mail.
   - A request flow diagram (mermaid) for: chat message -> intent classification -> handler -> validated JSON -> DB save -> response with edit link.
   - Which parts are deterministic code vs LLM (planning doc 6.1: LLM only for text understanding, diary generation, RAG answers).
   - Background jobs needed (notification sending, recurring occurrence generation, temp file cleanup, account deletion, diary generation if slow) and a simple mechanism (DB job table + polling worker, or APScheduler). Recommend one.
4. Create docs/prototype/DECISIONS.md with a table of decisions and your recommendation for each, marking which need my answer:
   sync vs async SQLAlchemy; Supabase or plain Postgres; auth token transport for a Next.js frontend (httpOnly cookie vs bearer) and refresh tokens; password hashing; LLM provider/model and structured-output method; agent orchestration (plain Python state machine vs LangGraph); embedding model and dimension; OCR provider; STT provider; local file storage now -> S3 later; mail in dev (Mailpit); PDF library with Korean fonts; recurrence rule format (RFC 5545 RRULE); timezone policy (store UTC timestamptz, business timezone Asia/Seoul); ID type (UUID v4/v7); pagination style; error response envelope; idempotency key for auto-save.
5. Create docs/prototype/DOMAIN_MODEL.md: a mermaid erDiagram for ALL P0+P1 entities from planning doc 6.3 (User, AuthIdentity, Pet, Conversation, Message, Attachment, Activity, ActivityTag, Photo, PhotoTag, Diary, DiaryPhoto, HealthNote, WeightMeasurement, MedicalVisit, TempDocument, Schedule, ScheduleOccurrence, Notification, NotificationSetting, PhotoSearchState, KnowledgeDocument, KnowledgeChunk, GuidanceEvent, Job). Mark which step creates each table. Note every ON DELETE rule needed for full account deletion (FR-059).
6. Create docs/prototype/API_OUTLINE.md: endpoint list per domain (method, path, request, response, auth, requirement IDs). Compare against frontend/app/_mock data shapes and list mismatches.
7. Create docs/prototype/PROGRESS.md with every step from the playbook as "not started".
8. docs/SETUP.md already has a section skeleton. Fill section 1 (prerequisites) only; later steps fill the rest.
Finally list the open questions (planning doc section 8 included) with your proposed defaults.
```

**확인사항**
- [ ] DECISIONS.md에서 "내 답 필요" 표시된 항목에 답했는가 (특히 sync/async, LLM 제공자, 토큰 전달 방식)
- [ ] ERD에 `user_id`·`pet_id` 소유권이 모든 개인 데이터 테이블에 있는가
- [ ] 진단서 원본·STT 음성이 영구 테이블이 아니라 임시 저장(TempDocument)으로 설계됐는가 (NFR-005, 007)
- [ ] 다이어리 사진이 원본 Photo 참조가 아니라 "사본"으로 설계됐는가 (FR-022)
- [ ] 통계 대상이 산책·병원·미용 Activity만인지, MedicalVisit·HealthNote가 빠졌는지 (FR-056)
- [ ] RAG 지식 테이블이 개인 데이터와 다른 스키마로 분리됐는가
- [ ] 프론트 목업 데이터와 API 응답 모양 차이 목록을 확인했는가
- [ ] 기획서 8장 미정 사항(비밀번호 정책, 알림 시각, 나이 계산 등)의 기본값을 내가 승인했는가

---

## 1. 개발 환경·백엔드 뼈대·공통 모듈

**프롬프트**
```
Step 1 of docs/prototype/PLAYBOOK.md. Follow docs/prototype/DECISIONS.md.

Build the development environment and backend foundation:
- docker-compose.yml: postgres with pgvector (named volume, healthcheck, port configurable via .env to avoid clashing with a locally installed Postgres), mailpit, backend (depends_on postgres healthy). Keep the existing frontend service working.
- .env.example with every key and safe placeholder values.
- app/core/config.py using pydantic-settings (env-specific: local/test/prod).
- app/core/db.py: engine, session dependency, connection pool settings.
- app/core/errors.py: one JSON error envelope {error: {code, message, details, request_id}} for HTTPException, validation errors and unhandled exceptions; never leak stack traces or personal data.
- app/core/logging.py: structured JSON logs, request ID middleware (accept X-Request-ID or generate), request ID propagated into logs; a redaction filter for emails, phone numbers, tokens.
- /health (liveness) and /health/ready (checks DB) endpoints.
- CORS settings for http://localhost:3000 from config.
- main.py only wires middleware, handlers and routers.
- pytest setup: a separate test database, fixtures, httpx/TestClient; tests for health, ready, error envelope, request ID header.
- requirements.txt / requirements-dev.txt pinned with ==; add ruff config and run it.
Write docs/SETUP.md so a teammate on Windows can go from zero to passing tests, including: installing prerequisites, creating venv in PowerShell, copying .env, docker compose commands, opening http://localhost:8000/docs, Mailpit UI, running tests, and a troubleshooting section (port 5432 in use, Docker not running, execution policy for venv activation, CRLF issues).
```

**확인사항**
- [ ] 새 PowerShell 창에서 SETUP.md만 보고 따라 했을 때 테스트까지 통과하는가 (직접 해보기)
- [ ] DB를 끄면 `/health/ready`가 실패하고 `/health`는 살아 있는가
- [ ] 에러 응답에 `request_id`가 있고, 로그에서 같은 ID로 찾을 수 있는가
- [ ] `.env` 값을 문서·코드·로그에 복사하지 않았는가
- [ ] Postgres 포트 충돌 시 `.env`로 바꿀 수 있는가
- [ ] Mailpit UI(보통 8025)가 열리는가

---

## 2. DB 기반

**프롬프트**
```
Step 2 of docs/prototype/PLAYBOOK.md.

- SQLAlchemy declarative Base with naming conventions for constraints (so Alembic diffs are stable), mixins: UUID primary key, created_at/updated_at as timestamptz (UTC), and an OwnedByUser/OwnedByPet mixin.
- Alembic configured to read the DB URL from settings, autogenerate enabled, first migration creates extensions (pgcrypto/uuid if needed, vector) and the `knowledge` schema only.
- Test strategy: run migrations once per test session on the test DB, wrap each test in a transaction rolled back at the end.
- A seed script (python -m app.scripts.seed) that is idempotent, for demo data later.
- Document migration commands (create, upgrade, downgrade, reset local DB) in docs/SETUP.md, plus "what to do when migrations conflict".
- Record conventions in docs/prototype/DECISIONS.md: delete policy (hard delete + ON DELETE CASCADE from user), enum storage (string + CHECK or native enum), money/numbers, timezone.
```

**확인사항**
- [ ] `alembic upgrade head` → `alembic downgrade base` → 다시 `upgrade`가 깨지지 않는가
- [ ] 모든 시간 컬럼이 `timestamptz`인가
- [ ] 테스트끼리 데이터가 섞이지 않는가 (같은 테스트를 두 번 돌려도 통과)

---

## 3. 이메일 인증·계정·권한

**프롬프트**
```
Step 3 of docs/prototype/PLAYBOOK.md. Requirements: FR-001, FR-002, FR-003, FR-007 (notification email verification part only), NFR-001, NFR-004, NFR-006, planning doc 6.1.1.

- Tables: users, auth_identities(provider, provider_user_id, user_id, unique(provider, provider_user_id)), refresh tokens or sessions per DECISIONS.md, notification email + verification state (separate from login identity).
- Endpoints under /api/v1/auth and /api/v1/me: signup (password + password confirm, confirm never stored or logged), login, logout, token refresh, get/update profile, change password, request/verify notification email (send via Mailpit).
- Password hashing with argon2; password policy from DECISIONS.md; no strength gauge.
- Login rate limiting / lockout for brute force (simple, documented).
- app/core/security.py: current_user dependency and a reusable ownership check helper that every later domain must use (returns 404, not 403, for other users' resources to avoid leaking existence - confirm with me).
- Tests: happy paths, wrong password, duplicate email, expired/invalid token, accessing another user's data, confirm-password not persisted.
- Update docs/SETUP.md with how to get a token and call protected endpoints from /docs (Authorize button) and from curl/PowerShell.
```

**확인사항**
- [ ] DB와 로그 어디에도 평문 비밀번호·비밀번호 확인값이 없는가
- [ ] 다른 사용자 토큰으로 내 리소스 접근이 막히는가
- [ ] 알림용 이메일 인증이 "로그인 계정 소유 증명"으로 쓰이지 않는가 (기획서 6.1.1)
- [ ] 로그아웃·토큰 만료 후 재사용이 막히는가
- [ ] 프론트(Next.js)에서 쓸 토큰 전달 방식이 DECISIONS.md와 일치하는가

---

## 4. 반려동물

**프롬프트**
```
Step 4 of docs/prototype/PLAYBOOK.md. Requirements: FR-004, FR-008, planning doc 1.2 and 6.3.

- pets table: name, species, age + age unit + age reference date, optional birth date, profile photo key (nullable, storage comes in step 7), status field reserved for P2 but not exposed.
- One pet per account enforced in the DB (unique constraint) and in the service; keep a registration history record if the planning doc requires it.
- Age display rule from DECISIONS.md (computed age from birth date, or from age + reference date) implemented as pure functions with unit tests including edge cases (month units, leap day).
- Endpoints: create, get, update. No delete in P0/P1 (FR-071 is P2) - confirm with the planning doc.
- Design every later table with pet_id so P3 multi-pet is a migration, not a rewrite; note this in DECISIONS.md.
```

**확인사항**
- [ ] 두 번째 반려동물 등록이 DB 수준에서도 막히는가 (동시 요청 2개 보내보기)
- [ ] 나이 계산이 시간대(KST) 기준으로 맞는가
- [ ] P2 기능(상태 관리, 영구 삭제)이 API에 노출되지 않았는가

---

## 5. AI 기반 계층

**프롬프트**
```
Step 5 of docs/prototype/PLAYBOOK.md. Requirements: NFR-008, NFR-016~023, NFR-029, NFR-030, planning doc 6.1.

Create app/ai/ with no domain logic:
- llm.py: LLMProvider interface (generate structured output into a Pydantic model, plain text), a real provider adapter per DECISIONS.md, and a FakeProvider driven by fixtures for tests. Model names, timeouts, max tokens and temperature come from settings.
- Structured output: validate against the Pydantic schema, retry with the validation error fed back (max N), then fail with a typed error the caller can show to the user.
- Retries with backoff for transient errors, overall timeout, circuit-breaker-like failure isolation so an LLM outage never breaks non-AI endpoints.
- prompts/: prompt templates as versioned files (name + version), loaded by name; every call logs prompt name/version, model, latency, token usage, estimated cost, request ID - never the user text.
- privacy.py: mask phone numbers, emails, addresses, resident numbers before any external AI call; unit tests with Korean examples.
- guardrails.py: wrap user text as data (delimiters), detect obvious prompt-injection patterns, block medical diagnosis/prescription outputs per NFR-020/022, a hook to post-check outputs.
- embeddings.py, ocr.py, stt.py: interfaces + fake implementations only (real adapters come in steps 9, 10, 14).
- evals/: a tiny harness that runs a YAML dataset of cases against a prompt and reports pass/fail; no network in pytest (real-model evals run only with a flag).
- A monthly/usage budget guard (stop calling the paid API above a configured limit in local dev).
Document in docs/SETUP.md how to set the API key, switch between fake and real provider, and run evals.
```

**확인사항**
- [ ] 변경한 동작의 타깃 테스트가 가짜 제공자로 통과하는가
- [ ] 로그에 사용자 원문·진단서 내용이 남지 않는가
- [ ] LLM이 이상한 JSON을 주면 재시도 후 사용자에게 안내 가능한 에러로 끝나는가
- [ ] 비용·토큰 사용량을 로그로 확인할 수 있는가
- [ ] 팀의 에이전트 설계(신영석 1.13~1.15)와 인터페이스가 맞물릴 수 있게 DECISIONS.md에 적었는가

---

## 6. 챗봇·의도 분류·기록 자동 저장 (중간발표 핵심)

**프롬프트**
```
Step 6 of docs/prototype/PLAYBOOK.md. Requirements: FR-010, FR-011, FR-012, FR-018, FR-024, FR-025, FR-026, FR-027, NFR-011, NFR-013, NFR-019, planning doc 3.1 and 6.2.

- Tables: conversations, messages, activities (type, occurred_at, posted_at, time_of_day, source, description, raw text), activity_tags.
- POST /api/v1/conversations/{id}/messages: classify intent (record, document, schedule, diary, food question/intake, disease question, other) via app/ai, route to a handler. In this step implement the "record" handler fully and return a clear "coming soon" response for other intents.
- Record handler: extract structured JSON (pet, type, date, time of day, description, tags, photo_ids), validate with Pydantic + business rules (single pet of the account, date not in the future, relative dates resolved in Asia/Seoul), ask a follow-up question only for missing/conflicting required values, then auto-save.
- Idempotency: Idempotency-Key header on message submit so retries never create duplicate activities (NFR-029); duplicate-activity detection rule from FR-025.
- Response includes what was saved and links (ids) to edit; PATCH/DELETE for activities.
- Use a deterministic state machine for the conversation flow (awaiting_clarification etc.) stored on the conversation.
- Tests with FakeProvider fixtures: clear record, ambiguous record needing a question, duplicate submit, LLM failure, another user's conversation.
- Add 10+ eval cases for intent classification and extraction in app/ai/evals.
- Seed script: a demo user + pet + a few activities for the mid-term demo.
```

**확인사항**
- [ ] "어제 저녁에 30분 산책했어" → 날짜가 KST 기준 어제로 저장되는가
- [ ] 같은 요청 두 번(네트워크 재시도) → 기록이 1개만 생기는가
- [ ] 애매한 입력에 필요한 것만 되묻는가, 의료적 추론을 하지 않는가
- [ ] 실제 LLM으로 평가 케이스를 돌려 정확도를 기록했는가
- [ ] 중간발표 시연 시나리오(가입→반려동물 등록→챗봇 기록→저장 확인)가 Swagger에서 끝까지 되는가

---

## 7. 파일 저장소·사진첩

**프롬프트**
```
Step 7 of docs/prototype/PLAYBOOK.md. Requirements: FR-015, FR-016, FR-017, FR-019, FR-020, FR-021, FR-022, FR-023, FR-064 (P1), FR-065 (P1), NFR-007, NFR-009, NFR-012.

- app/core/storage.py: StorageBackend interface (put, get stream, delete, signed/temporary URL) with LocalDiskStorage now and an S3Storage stub; keys are opaque UUID paths, never user filenames. Separate areas: photos, diary copies, temp documents.
- Upload validation: size limit, MIME sniffing (not just extension), image re-encode or decode check, max image dimensions, thumbnail generation.
- EXIF: extract taken_at (FR-064), then strip all EXIF including GPS before storing (privacy) - record this decision.
- Tables: photos (taken_at, activity_date, posted_at separated per FR-020, comment), photo_tags, activity_photos link.
- Endpoints: upload (multipart), list with filters and pagination, detail, update comment/tags, delete, link/unlink to activity (P1).
- Deleting a photo must not break diaries (diaries keep their own copy - implemented in step 11; leave a TODO and a test placeholder).
- Kakao share: confirm with the planning doc what the backend must provide (e.g. a share URL/metadata) and implement only that.
- Serve files only through authorized endpoints or short-lived signed URLs.
- Document storage folders, cleanup and how to switch to S3 in docs/SETUP.md.
```

**확인사항**
- [ ] 확장자만 바꾼 비이미지 파일이 거절되는가
- [ ] 저장된 사진에 GPS 정보가 없는가 (EXIF 뷰어로 확인)
- [ ] 다른 사용자가 파일 URL로 내 사진에 접근할 수 없는가
- [ ] 촬영일·활동일·게시일이 각각 따로 저장되는가

---

## 8. 대화 이력·사진 자연어/연속 검색 (P1)

**프롬프트**
```
Step 8 of docs/prototype/PLAYBOOK.md. Requirements: FR-060, FR-061, FR-062, FR-063 (backend part only), FR-066, NFR-005, planning doc 6.2 and 6.3 photo search rules.

- Conversation list, create, rename (if in scope), delete. Deleting a conversation must not delete confirmed records (NFR-005).
- Natural-language photo search: LLM parses the request into a typed filter (date ranges, places/keywords, activity types, tags); the DB query is deterministic SQL over photo date, comment, tags and linked activity description. No image recognition. Empty result returns a clear "no results" message.
- Continuous search: store per-conversation search state (conditions + result photo ids); follow-up messages add/replace/remove conditions; a new conversation starts empty; reopening restores the last state; deleted photos are excluded.
- Postgres full-text or trigram search for Korean comments - choose and justify in DECISIONS.md (pg_trgm is usually simpler for Korean).
- Tests and eval cases for multi-turn search ("작년 여름 바다 사진" -> "그중 산책한 날만" -> "태그 빼고").
```

**확인사항**
- [ ] 대화 삭제 후에도 활동·사진 기록이 남는가
- [ ] 이어지는 검색에서 조건이 누적·교체·제거되는가
- [ ] 사진 내용을 "보고" 판단하지 않는가 (메타데이터만 사용)

---

## 9. 건강관리·진단서 OCR·건강 PDF

**프롬프트**
```
Step 9 of docs/prototype/PLAYBOOK.md. Requirements: FR-013, FR-028~FR-037, NFR-002, NFR-007, NFR-008, NFR-014, NFR-017, NFR-018, planning doc 3.4.

- Tables: weight_measurements, health_notes, medical_visits, temp_documents (status, expires_at).
- Manual entry endpoints for weight/notes and a weight history endpoint for the graph.
- Document flow: upload to temp storage -> OCR (real adapter per DECISIONS.md, fake in tests) -> mask identifiers -> LLM structured extraction -> draft returned for review -> user approves/edits -> save medical visit -> delete temp original and derivatives. Cleanup on success, failure, cancel and expiry (background job). Duplicate check against existing visits.
- Medical records never increment activity stats (FR-056).
- Health record PDF export (FR-037) with Korean fonts; choose the PDF library in DECISIONS.md considering Windows/Docker (e.g. run in Docker if system libs are needed).
- Tests: approve path, reject path, OCR failure, expiry cleanup, no raw document text in logs.
```

**확인사항**
- [ ] 승인 전에는 진료 기록이 DB에 저장되지 않는가
- [ ] 처리 후(성공·실패·취소·만료 모두) 임시 원본 파일이 지워지는가
- [ ] PDF에서 한글이 깨지지 않는가
- [ ] 외부 AI로 보내는 텍스트가 마스킹된 최소 텍스트인가

---

## 10. RAG (위험 음식·일반 질병)

**프롬프트**
```
Step 10 of docs/prototype/PLAYBOOK.md. Requirements: FR-053, FR-054, FR-055, NFR-020~NFR-024, planning doc 4.

- knowledge schema: knowledge_documents (source, license/permission, reviewed_by, reviewed_at, species, food name, category, valid_from), knowledge_chunks (text, embedding vector, metadata), guidance_events.
- Ingestion CLI: load reviewed source files from a data folder, chunk, embed, upsert; re-runnable; refuse documents without source/permission metadata.
- Retrieval: species filter + vector similarity (+ keyword fallback), top-k with a minimum score; answers must cite sources and reference date; if nothing relevant, say so instead of guessing.
- Food question ("먹어도 돼?"): answer only, no activity record. Food intake ("먹었어"): fast safety guidance first, then save a record for clear facts only.
- Disease questions: general info only, never individual diagnosis or prescription; add a disclaimer and "contact a vet" guidance for emergencies.
- RAG knowledge must never be written into personal records or diaries as personal facts (NFR-016).
- Evals: 15+ cases (dangerous food, safe food, unknown food, intake emergency, diagnosis request that must be refused, injection attempt).
- Document the data folder format and ingestion command in docs/SETUP.md. Use a small sample dataset until the team's reviewed data (WBS 2.1~2.5) is ready.
```

**확인사항**
- [ ] 모든 답변에 출처와 기준일이 붙는가
- [ ] 지식에 없는 음식은 "모른다"고 답하는가
- [ ] 진단·처방 요청을 거절하는가
- [ ] 출처·이용 허락 정보가 없는 문서는 적재가 거부되는가

---

## 11. 다이어리 생성·승인·PDF

**프롬프트**
```
Step 11 of docs/prototype/PLAYBOOK.md. Requirements: FR-038~FR-044, FR-067 (P1), NFR-016, NFR-026, planning doc 3.3.

- Tables: diaries (period, topic, status draft/approved, body, source record ids), diary_photos (independent copied file keys).
- Generation only on user request: SQL query of confirmed records (auto-saved activities + approved medical records, never unapproved drafts or RAG text) for one pet and the requested period -> LLM selects relevant facts and writes a draft -> a verification pass checks every sentence is grounded in source records -> draft returned for review. Long periods: split and summarize per the planning doc.
- Photo candidates 1-2 per diary; on approval copy files into the diary area so later photo deletion keeps the diary intact (complete the step 7 TODO test).
- List, detail, edit, delete; behavior when source records change (FR-043).
- If generation is slow, run it as a background job with a status endpoint.
- Diary PDF export (P1) reusing the step 9 PDF setup.
- Evals: grounding checks (no invented facts), excluded unapproved records.
```

**확인사항**
- [ ] 원본 사진 삭제 후에도 다이어리 사진이 보이는가
- [ ] 기록에 없는 사실이 초안에 들어가지 않는가 (평가로 확인)
- [ ] 승인 전 초안은 목록에 "확정"으로 보이지 않는가

---

## 12. 캘린더·반복 일정·통계

**프롬프트**
```
Step 12 of docs/prototype/PLAYBOOK.md. Requirements: FR-045~FR-050, FR-056, planning doc 3.2 and 6.2 schedule completion.

- Tables: schedules (title, type, start, RRULE, timezone, reminder offset), schedule_occurrences (materialized per occurrence, status, per-occurrence overrides, linked activity id).
- Generate occurrences for a rolling window (background job) using RFC 5545 RRULE in Asia/Seoul; handle "this occurrence only" vs "this and following" edits.
- Completing an occurrence never creates an activity or changes stats automatically; optional link to an existing activity.
- Calendar endpoint merging past activities and future occurrences for a month range.
- Stats: weekly/monthly counts of walk/hospital/grooming activities only, week start defined in DECISIONS.md.
- Schedule intent in the chat handler (from step 6) now creates schedules.
- Tests around month boundaries, DST-free KST, end-of-month recurrence (31st), deleting a series.
```

**확인사항**
- [ ] 매월 31일 반복 일정이 30일인 달에 어떻게 되는지 정했는가
- [ ] 일정 완료가 통계 건수를 바꾸지 않는가
- [ ] 진료 기록이 통계에서 빠지는가

---

## 13. 알림

**프롬프트**
```
Step 13 of docs/prototype/PLAYBOOK.md. Requirements: FR-051, FR-052, FR-058, FR-068 (P1), NFR-025.

- Tables: notifications (in-app inbox, read state), notification_settings (default reminder time, P1), outbound email queue with status and dedupe key.
- Worker: picks due occurrences, creates in-app notifications, sends email only to a verified notification address, dedupes, retries with limit, and never includes sensitive content in the email body.
- Default reminder time server-wide for P0, user-configurable for P1.
- Endpoints: list, unread count (for the top bell icon), mark read, settings.
- Document how to run the worker locally and see emails in Mailpit in docs/SETUP.md.
```

**확인사항**
- [ ] 워커를 두 번 띄워도 알림·메일이 중복되지 않는가
- [ ] 이메일 미인증 사용자에게는 인앱 알림만 가는가
- [ ] Mailpit에서 메일 본문에 민감 정보가 없는가

---

## 14. 음성 입력 (STT)

**프롬프트**
```
Step 14 of docs/prototype/PLAYBOOK.md. Requirements: FR-014, NFR-005, v2.9 planning and screen design.

- Upload audio to temp storage -> STT (real adapter per DECISIONS.md) -> return transcript for the user to confirm/edit -> only the confirmed text is submitted through the normal message flow. No activity is created before confirmation.
- Limits: maximum 30 seconds and 10 MB; show the transcript while speaking; allow review/edit and resend; delete audio after transcription, failure or expiry.
- The current provider transcribes after recording stops. Do not mark FR-014 complete until the live transcript method/provider is validated and implemented; record technical findings in TEAM_DISCUSSION.md.
- Tests with the fake STT; document provider setup and cost in docs/SETUP.md.
```

**확인사항**
- [ ] 전사문 확인 전에는 기록이 생성되지 않는가
- [ ] 음성 원본이 처리 후 지워지는가

---

## 15. Google·카카오 로그인

**사전 준비 (직접):** Google·카카오 앱 등록 및 callback URL 준비. 인증 공급자·Supabase 연결 범위와 테스트 계정 정책을 확인한다. 비밀값을 문서에 기록하지 않는다.

**프롬프트**
```
Step 15 of docs/prototype/PLAYBOOK.md. Requirements: FR-005, FR-006, FR-007, v2.9 planning doc 6.1.1.

- Add Google and Kakao login only; remove Crumbie email/password signup and login from the product flow.
- Use provider subject IDs as identities. Never merge accounts automatically because emails match; do not add provider linking/unlinking unless the planning document is revised.
- Determine whether Supabase Auth or the existing backend will own OAuth sessions before implementing the provider callback.
- Test mocked provider responses for success, cancel, invalid state, and same-email conflict.
- Document callback URLs and test setup without recording client secrets.
```

**확인사항**
- [ ] Google·카카오 외 이메일/비밀번호 로그인 경로가 노출되지 않는가
- [ ] 같은 이메일의 다른 provider 계정이 자동 병합되지 않는가
- [ ] client secret이 서버 비밀 저장소에만 있는가

---

## 16. 회원 탈퇴·전체 삭제 (P1)

**프롬프트**
```
Step 16 of docs/prototype/PLAYBOOK.md. Requirements: FR-059, NFR-003, NFR-010, planning doc 6.3 deletion rules.

- Withdrawal: final confirmation -> immediately revoke all tokens and block login -> enqueue a deletion job -> job deletes all DB rows (cascade) and every file (photos, diary copies, temp docs, audio) and cancels scheduled emails -> deletion status tracked, retryable and auditable without keeping personal data.
- Separate "access blocked" from "physical deletion completed".
- Legal retention exceptions: list them in DECISIONS.md (likely none for the prototype).
- A test that creates data in every table and every storage area for a user, withdraws, runs the job, and asserts nothing remains for that user while another user's data is untouched.
```

**확인사항**
- [ ] 모든 테이블·파일 영역에서 해당 사용자 데이터가 0건인가
- [ ] 탈퇴 직후 기존 토큰이 바로 막히는가
- [ ] 다른 사용자 데이터는 그대로인가

---

## 17. 마감

**프롬프트**
```
Step 17 of docs/prototype/PLAYBOOK.md. Requirements: NFR-033~NFR-039.

1. Run only tests covering changed behavior; do not run the full suite unless the user requests it. Run the relevant static checks and report any gaps.
2. Export docs/api/openapi.json and write docs/api/API.md (Korean) grouped by screen (SCR-xx) with example requests/responses.
3. Measure p50/p95 latency of key non-AI endpoints with a simple load script; record results.
4. Write and test backup/restore commands for the DB and the storage folder.
5. Security pass: authorization on every endpoint (list any endpoint without ownership checks), secrets, logs redaction, upload limits, rate limits.
6. Verify docs/SETUP.md by following it in a fresh copy of the folder (new venv, new DB volume); fix every gap.
7. Write docs/prototype/PORTING.md: how to move each step into the team repo as separate PRs in order (which files, which migration, which requirement IDs), and which decisions need team agreement first.
```

**확인사항**
- [ ] 팀원 한 명에게 SETUP.md만 주고 실행시켜 봤는가
- [ ] PORTING.md 순서대로 팀 레포 PR을 쪼갤 수 있는가
- [ ] 이홍진의 1.10·1.11 산출물로 쓸 수 있게 ERD·API 문서를 공유했는가

---

## 놓치기 쉬운 것 (전 단계 공통)

**아키텍처**
- AI 호출은 느리고 실패한다. 다이어리 생성·OCR처럼 오래 걸리는 작업은 백그라운드 작업 + 상태 조회 API로 빼야 HTTP 타임아웃이 안 난다.
- LLM은 DB에 직접 쓰지 않는다. JSON을 돌려주고, 코드가 검증한 뒤 저장한다.
- 팀의 에이전트 설계(신영석)와 겹친다. 프로토타입의 `app/ai` 인터페이스는 "교체 가능한 자리"로 두고, 실제 프롬프트·그래프는 팀 결과로 바꿔 끼운다고 생각하기.

**API**
- 재시도에 안전해야 한다 (Idempotency-Key). 채팅·업로드는 네트워크가 끊겨도 중복 저장되면 안 된다.
- 다른 사용자 리소스는 403 대신 404로 응답할지 정해두기 (존재 여부 노출 방지).
- 페이지네이션·정렬·필터 규칙을 처음에 통일하기. 나중에 바꾸면 프론트 전체가 흔들린다.
- 프론트 목업(`frontend/app/_mock`)의 데이터 모양과 응답을 맞추면 연결이 빠르다.
- Next.js에서 호출하려면 CORS, 쿠키 사용 시 SameSite·CSRF를 같이 고려해야 한다.

**데이터**
- 시간: 저장은 UTC, "어제·이번 주·매월 말일" 해석은 Asia/Seoul. 이 규칙이 통계·일정·다이어리 기간 전부에 영향을 준다.
- 하드 삭제 + cascade를 기본으로 하면 탈퇴(16단계)가 쉬워진다. 파일은 DB cascade로 안 지워지므로 따로 추적해야 한다.
- 다중 반려동물(P3)을 생각해 지금부터 모든 개인 테이블에 `pet_id`.

**LLM 품질·비용**
- 평가 데이터셋을 단계마다 조금씩 쌓기. 프롬프트를 바꿀 때마다 돌려서 좋아졌는지 확인한다 (팀 3.37·3.40과 연결).
- 개발 중 API 비용 상한을 걸어두기. 테스트는 항상 가짜 제공자로.
- 프롬프트 인젝션: 사용자 글·RAG 문서 안의 "이전 지시 무시" 같은 문장이 지시로 동작하지 않게.

**개인정보·보안**
- 사진 EXIF의 GPS 위치는 저장 전에 제거.
- 진단서·음성 원본은 임시 저장만, 로그·캐시·채팅 첨부에 남기지 않기.
- 외부 AI로는 마스킹한 최소 텍스트만 보내기 (NFR-008).

**개발 환경 (Windows)**
- `.gitattributes`로 줄바꿈 고정. CRLF 셸 스크립트는 리눅스 컨테이너에서 깨진다.
- 로컬에 Postgres가 이미 설치돼 있으면 5432 포트가 충돌한다.
- PowerShell에서 venv 활성화가 막히면 실행 정책을 바꿔야 한다 (SETUP.md에 기록).
- PDF 라이브러리 중 일부는 Windows에서 시스템 라이브러리 설치가 필요하다. Docker 안에서 돌리는 쪽이 안전하다.

**팀과의 관계**
- 프로토타입 결정 중 팀 합의가 필요한 것(sync/async, 토큰 방식, LLM 제공자, 마이그레이션)은 DECISIONS.md에 표시해두고 이홍진·신영석과 공유하기.
- 팀 레포로 옮길 때는 PR 300줄 규칙이 있으니 단계별·도메인별로 잘게 쪼개서 이식한다 (17단계 PORTING.md).
