# 크럼비 API 초안 (P0 + P1)

- 기준: 기획서·화면설계서 v2.9 (2026-12-18), DECISIONS.md, DOMAIN_MODEL.md. 확정 계약은 단계마다 `docs/api/openapi.json`으로 내보낸다.
- 이 문서는 **목록과 모양**만 정한다. 필드 상세는 각 단계에서 Pydantic 스키마로 확정한다.

## 1. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 경로 | `/api/v1/<리소스 복수형>`. 반려동물에 속한 리소스는 `/api/v1/pets/{pet_id}/...` (팀 AGENTS.md 예시와 같음, P3 대비). 개별 항목 수정·삭제도 같은 접두사를 쓴다 |
| JSON | `snake_case`. 날짜 `YYYY-MM-DD`, 시각 ISO 8601 + 오프셋 (D-14) |
| 인증 | httpOnly 쿠키, Swagger·테스트용 Bearer 허용 (D-03). 상태 변경 요청에 `X-CSRF-Token` |
| 소유권 | 다른 사용자 리소스는 404 (D-19) |
| 멱등 | 생성·승인 요청에 `Idempotency-Key` 헤더 (D-18). 표에서 **IK** 표시 |
| 목록 | `?limit=20&cursor=...` → `{items, next_cursor}` (D-16) |
| 오류 | `{"error": {code, message, details, request_id}}` (D-17) |
| 상세 이동 | 응답은 URL 대신 참조 `{"type": "activity", "id": "...", "date": "2026-12-09"}`를 준다. 화면 주소는 프론트가 만든다 |

**인증 열 표기:** 공개 = 로그인 불필요 / 로그인 = 로그인 필요 / 소유 = 로그인 + `pet_id`·리소스 소유 검사 / 공유 토큰 = 공유 링크 토큰만

## 2. 엔드포인트

### 2.1 운영

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/health` | — | `{status}` | 공개 | NFR-032 | 1 |
| GET | `/health/ready` | — | `{status, checks: {db}}` | 공개 | NFR-032 | 1 |

### 2.2 인증 (`/api/v1/auth`)

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/auth/signup` | `{email, password, password_confirm}` | `Me` + 쿠키 | 공개 | FR-001, NFR-006 | 3 |
| POST | `/auth/login` | `{email, password}` | `Me` + 쿠키 | 공개 | FR-002 | 3 |
| POST | `/auth/logout` | — | 204, 쿠키 삭제, 세션 폐기 | 로그인 | FR-002 | 3 |
| POST | `/auth/refresh` | (리프레시 쿠키) | 204 + 새 쿠키 | 공개(쿠키) | FR-002 | 3 |
| GET | `/auth/oauth/{provider}/start` | `?mode=login\|link` | 302 → 공급자 | 공개 / link는 로그인 | FR-005, FR-006, FR-007 | 15 |
| GET | `/auth/oauth/{provider}/callback` | `code, state` | 302 → 프론트 `?result=<code>` (`logged_in`, `signed_up`, `linked`, `email_conflict`, `identity_taken`, `cancelled`) | 공개 | FR-005~007 | 15 |

### 2.3 내 계정 (`/api/v1/me`)

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/me` | — | `Me {id, login_email, display_name, has_password, identities[], notification_email, notification_email_verified, pet_id}` | 로그인 | FR-003 | 3 |
| PATCH | `/me` | `{display_name}` | `Me` | 로그인 | FR-003 | 3 |
| PUT | `/me/login-email` | `{new_email, current_password}` | `Me` | 로그인 | FR-003, NFR-003 | 3 |
| PUT | `/me/password` | `{current_password, new_password, new_password_confirm}` | 204 (다른 세션 폐기) | 로그인 + 비밀번호 수단 | FR-003, NFR-006 | 3 |
| PUT | `/me/notification-email` | `{email}` | `{email, verified: false}` + 확인 메일 | 로그인 | FR-007 | 3 |
| POST | `/me/notification-email/verify` | `{token}` | `{email, verified: true}` | 공개(토큰) | FR-007 | 3 |
| DELETE | `/me/notification-email` | — | 204 (이메일 발송 중지) | 로그인 | FR-007, NFR-025 | 3 |
| GET | `/me/identities` | — | `[{id, provider, email, linked_at}]` | 로그인 | FR-003, FR-007 | 15 |
| DELETE | `/me/identities/{id}` | — | 204. 마지막 수단이면 409 | 로그인 | FR-007 | 15 |
| POST | `/me/withdrawal` | `{current_password 또는 재인증 토큰, confirm: true}` | 202 `{status: "deleting"}`, 쿠키 삭제 | 로그인 | FR-059, NFR-003, NFR-010 | 16 |

### 2.4 반려동물 (`/api/v1/pets`)

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/pets` | — | `[Pet]` (0~1개) | 로그인 | FR-004 | 4 |
| POST | `/pets` | `{name, species, age_value, age_unit, birth_date?}` **IK** | `Pet` / 409 `pet_already_registered` | 로그인 | FR-004, FR-008, NFR-015 | 4 |
| GET | `/pets/{pet_id}` | — | `Pet {id, name, species, age_value, age_unit, age_reference_date, birth_date, display_age, profile_photo_url}` | 소유 | FR-008 | 4 |
| PATCH | `/pets/{pet_id}` | 위 필드 일부 | `Pet` | 소유 | FR-008 | 4 |
| GET | `/pets/{pet_id}/health-profile` | — | `HealthProfile {neutered, allergies, conditions}` (null = 미기록) | 소유 | FR-030 | 9 |
| PUT | `/pets/{pet_id}/health-profile` | 같은 모양 | `HealthProfile` | 소유 | FR-030, NFR-018 | 9 |

### 2.5 홈

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/pets/{pet_id}/home` | — | `{recent_photos[4], recent_activities[4], upcoming_occurrences[3], recent_diaries[2]}` 각 항목에 참조 | 소유 | FR-009 | 12 (도메인이 다 생긴 뒤) |

### 2.6 대화·챗봇 (`/api/v1/conversations`)

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/conversations` | `{}` | `Conversation {id, title, created_at}` | 로그인 | FR-010 | 6 |
| GET | `/conversations` | `limit`, `cursor` | `{items: [{id, title, created_at, last_message_at}], next_cursor}`. 메시지를 보낸 적 있는 대화만, 최근 대화순 | 로그인 | FR-060 (P1) | 8 |
| GET | `/conversations/{id}` | — | `Conversation` + `photo_search {conditions, summary, photo_ids}` (검색한 적 없으면 `null`. `photo_ids`는 그 뒤 삭제된 사진 제외) | 소유 | FR-060, FR-062 | 6 / 8 |
| PATCH | `/conversations/{id}` | `{title}` (1~60자) | `Conversation` | 소유 | FR-060 | 8 |
| DELETE | `/conversations/{id}` | — | 204. 메시지·검색 상태만 지워지고 활동·사진은 유지 | 소유 | FR-061, NFR-005 | 8 |
| GET | `/conversations/{id}/messages` | cursor | `{items: [Message], next_cursor}` | 소유 | FR-060 | 6 |
| POST | `/conversations/{id}/messages` | `{content, input_source: "text"\|"voice", photo_ids[], temp_document_id?}` (7단계: `content`는 사진이 있으면 비워도 됨. 남의 사진·없는 사진은 404 `photo_not_found`) **IK** | `ChatReply {user_message, assistant_message: {content, cards[]}}` | 소유 | FR-010~012, FR-024~027, NFR-013, NFR-019 | 6 |
| POST | `/conversations/{id}/actions` | `{action_id, values?}` (카드 버튼: 되묻기 답, 초안 저장/취소, 범위 확인) **IK** | `ChatReply` | 소유 | FR-012, FR-035, FR-040 | 6 |

사진 검색 (8단계): 메시지에 "작년 여름 바다 사진 보여줘"처럼 보내면 의도가 `photo_search`로 분류되어 `search_result` 카드가 온다. 이어서 "그중 산책한 날만", "태그 빼고"를 보내면 같은 대화의 조건이 더해지거나 빠지고 결과가 새로 계산된다. 새 대화는 조건이 비어 있다.

```json
{
  "kind": "search_result",
  "title": "사진 2장을 찾았어요",
  "body": "기간 2025-06-01 ~ 2025-08-31 · 단어 바다",
  "refs": [{"type": "photo", "id": "…", "date": "2025-07-10"}],
  "fields": {"count": 2, "limited": false, "conditions": {"date_from": "2025-06-01", "date_to": "2025-08-31", "keywords": ["바다"], "activity_types": [], "tags": []}},
  "actions": [{"id": "open", "label": "사진첩에서 보기", "kind": "open"}]
}
```

- 결과가 없으면 `title: "찾는 사진이 없어요"`, `refs: []`이고 조건은 그대로 저장되어 이어 말로 바꿀 수 있다. 조건이 하나도 없으면 `kind: notice`("어떤 사진을 찾을까요?")만 온다.
- 검색 대상은 사진 날짜·코멘트·태그와 연결된 활동의 유형·제목·설명·태그뿐이다. 사진 속 모습은 보지 않는다. 단어는 글자 그대로 포함되어야 한다 (S8-02).
- 최대 60장 (`fields.limited`가 `true`면 더 있음). 사진 주소는 카드에 없고 사진 API로 받는다 (S8-07).

`cards[]` 모양 (6단계에서 확정, DECISIONS.md S6-16. `body` 추가, `kind`에 `notice` 추가. 버튼 `choice`·`cancel`은 `/actions`, `open`·`edit`·`delete`는 `refs` 대상 REST API):

```json
{
  "kind": "saved | question | failed | notice | draft | warning | answer | search_result | range_confirm",
  "title": "산책 기록을 저장했어요",
  "body": "공원 산책",
  "refs": [{"type": "activity", "id": "…", "date": "2026-12-09"}],
  "fields": {"occurred_on": "2026-12-09", "date_source": "posting_default", "time_of_day": null, "tags": ["첫눈"]},
  "actions": [{"id": "…", "label": "수정", "kind": "edit"}],
  "sources": [{"title": "…", "org": "…", "updated_on": "2026-06-01"}]
}
```

### 2.7 음성 입력

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/voice-transcriptions` | multipart `audio` (16비트 단일 채널 PCM WAV, ≤60초, ≤10MB), **IK** | `{transcript}`. 원본과 전사문은 서버 저장·캐시 없이 처리. 확인한 글은 메시지 API로 `input_source="voice"` 전송 | 로그인 | FR-014, NFR-005 | 14 |

중복 식별값은 재과금 방지를 위해 처리 여부만 보관한다. 전사문은 보관하지 않으므로 완료된 식별값을 재전송하면 409를 반환한다.

### 2.8 활동

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/pets/{pet_id}/activities` | `?from&to&type&cursor` | `{items: [Activity], next_cursor}` | 소유 | FR-024, FR-045 | 6 |
| GET | `/pets/{pet_id}/activities/{id}` | — | `Activity {id, type, title, description, occurred_on, date_source, time_of_day, occurred_at, posted_at, input_source, tags[], photo_ids[]}` | 소유 | FR-027 | 6 |
| PATCH | `/pets/{pet_id}/activities/{id}` | `{type?, title?, description?, occurred_on?, time_of_day?, tags?, update_linked_photos?: bool}` (`type`은 6단계 추가, `update_linked_photos`는 7단계, 기본 false) | `Activity` | 소유 | FR-024, FR-026, FR-049 | 6 |
| DELETE | `/pets/{pet_id}/activities/{id}` | — | 204 (연결 사진은 남음) | 소유 | FR-024 | 6 |

### 2.9 사진

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/pets/{pet_id}/photos` | multipart `files[]` (+ 선택 `taken_at`, `activity_date`, `comment`) **IK** | `{items: [Photo]}` (7단계에서 배열→객체로 통일). 챗봇은 이 id를 메시지의 `photo_ids`로 보낸다. 한 장이라도 실패하면 전부 취소 | 소유 | FR-016, FR-020, FR-064, NFR-009 | 7 |
| GET | `/pets/{pet_id}/photos` | `?from&to&tag&cursor` | `{items: [Photo], next_cursor}` | 소유 | FR-019 | 7 |
| GET | `/pets/{pet_id}/photos/{id}` | — | `Photo {id, pet_id, url, thumbnail_url, width, height, activity_date, activity_date_source, taken_at, posted_at, comment, tags[], activity_id?, activity: {id, type, title, occurred_on}?, created_at}` | 소유 | FR-019, FR-020 | 7 |
| PATCH | `/pets/{pet_id}/photos/{id}` | `{comment?, tags?, activity_date?, update_linked_activity?: bool}` | `Photo`. 연결 활동이 있는데 `update_linked_activity`가 없으면 409 `confirm_activity_date_change` | 소유 | FR-017, FR-021 | 7 |
| DELETE | `/pets/{pet_id}/photos/{id}` | — | 204 (다이어리 사본 유지, 공유 링크 무효) | 소유 | FR-022, FR-023 | 7 |
| PUT | `/pets/{pet_id}/photos/{id}/activity` | `{activity_id}` | `Photo` | 소유 | FR-065 (P1) | 7 |
| DELETE | `/pets/{pet_id}/photos/{id}/activity` | — | `Photo` | 소유 | FR-065 (P1) | 7 |
| POST | `/pets/{pet_id}/photos/search` | `{query, conversation_id?, mode?: "new"\|"refine"}` | `{conditions: [{kind, value, label}], items: [Photo], next_cursor}` | 소유 | FR-066, FR-062 (P1) | 8 |
| GET | `/api/v1/files/{token}` | — | 이미지 바이트 (JPEG). 서명 URL은 사진 응답의 `url`·`thumbnail_url`로만 받고 기본 15분 유효 (S7-04) | 서명 | NFR-004 | 7 |

### 2.10 공유 링크

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/pets/{pet_id}/photos/{id}/share-links` | `{shared_fields}` | `ShareLink {id, target_type, target_id, shared_fields[], expires_at, created_at, url}` (카카오 공유 UI에 넘길 링크. `shared_fields`는 comment·date·tags·pet_name 중 고른 것, 기본 7일·최대 30일. `url`은 이 응답에서만, 이후 조회는 null) | 소유 | FR-023 | 7 |
| POST | `/pets/{pet_id}/diaries/{id}/share-links` | `{shared_fields, photo_ids}` | `ShareLink` (승인된 다이어리만) | 소유 | FR-044 | 11 |
| GET | `/share-links?target_type&target_id` | — | `[ShareLink]` (활성 링크 확인) | 로그인 | FR-023, FR-044 | 7 |
| DELETE | `/share-links/{id}` | — | 204 | 로그인 + 소유 | FR-023, FR-044 | 7 |
| GET | `/public/shares/{token}` | — | 공유된 항목만 (`image_url`, `thumbnail_url`, 고른 `comment`·`activity_date`·`tags`·`pet_name`, `expires_at`, `og` 메타데이터). 만료·해제·없음은 404 `share_not_found` | 공유 토큰 | FR-023, FR-044 | 7 |

### 2.11 건강관리

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/pets/{pet_id}/weights` | `?from&to` | `[Weight {id, measured_on, weight_kg, source, medical_visit_id}]` (그래프용 전체) | 소유 | FR-031, FR-032 | 9 |
| POST / PATCH / DELETE | `/pets/{pet_id}/weights[/{id}]` | `{measured_on, weight_kg}` | `Weight` | 소유 | FR-031 | 9 |
| GET | `/pets/{pet_id}/health-notes` | `?from&to&cursor` | `{items: [HealthNote {id, noted_on, kind, text, medical_visit_id}]}` | 소유 | FR-034 | 9 |
| PATCH / DELETE | `/pets/{pet_id}/health-notes/{id}` | `{noted_on?, kind?, text?, medical_visit_id?}` | `HealthNote` | 소유 | FR-034 | 9 |
| GET | `/pets/{pet_id}/medical-visits` | cursor | `{items: [MedicalVisit {id, visited_on, hospital_name, kind, summary, items[]}]}` | 소유 | FR-033 | 9 |
| PATCH / DELETE | `/pets/{pet_id}/medical-visits/{id}` | 일부 필드 | `MedicalVisit` | 소유 | FR-033 | 9 |
| POST | `/pets/{pet_id}/medical-documents` | multipart `file` **IK** | `MedicalDocument {id, status}` (202, 워커 처리) | 소유 | FR-029, FR-013 | 9 |
| GET | `/pets/{pet_id}/medical-documents/{id}` | — | `{status, masking: {masked_count, needs_confirmation[]}, draft?, duplicates[]}` | 소유 | FR-029, FR-035 | 9 |
| POST | `/pets/{pet_id}/medical-documents/{id}/confirm-masking` | `{proceed: bool}` | 상태 | 소유 | FR-029, NFR-007 | 9 |
| POST | `/pets/{pet_id}/medical-documents/{id}/approve` | `{fields 수정본, acknowledge_duplicate: bool}` **IK** | `MedicalVisit` (원본 폐기) | 소유 | FR-033, FR-035, FR-036 | 9 |
| POST | `/pets/{pet_id}/medical-documents/{id}/cancel` | — | 204 (원본 폐기) | 소유 | FR-013, FR-015 | 9 |
| GET | `/pets/{pet_id}/health/export.pdf` | `?from&to` | `application/pdf` | 소유 | FR-037 | 9 |

### 2.12 다이어리

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/pets/{pet_id}/diaries` | `{period_start, period_end, topic?, confirm_large_range?: bool}` **IK** (주로 챗봇이 호출) | 202 `{diary_id, status: "generating"}` 또는 `range_confirm` 필요 응답 | 소유 | FR-038, FR-039, NFR-026 | 11 |
| GET | `/pets/{pet_id}/diaries` | cursor | 승인된 것만 `{items: [DiarySummary {id, title, period_start, period_end, topic, cover_photo_url, created_at}]}` | 소유 | FR-041 | 11 |
| GET | `/pets/{pet_id}/diaries/{id}` | — | `Diary {id, status, title, period, topic, paragraphs: [{text, sources: [ref]}], photos: [{id, url}], activity_counts}` | 소유 | FR-041, NFR-016 | 11 |
| POST | `/pets/{pet_id}/diaries/{id}/approve` | `{title, paragraphs, photo_ids}` **IK** | `Diary` (사진 사본 생성) | 소유 | FR-040 | 11 |
| PATCH | `/pets/{pet_id}/diaries/{id}` | `{title?, paragraphs?}` | `Diary` | 소유 | FR-042 | 11 |
| DELETE | `/pets/{pet_id}/diaries/{id}` | — | 204 (사본·공유 링크 삭제) | 소유 | FR-042 | 11 |
| GET | `/pets/{pet_id}/diaries/{id}/export.pdf` | — | `application/pdf` | 소유 | FR-067 (P1) | 11 |

### 2.13 일정·캘린더

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| POST | `/pets/{pet_id}/schedules` | `{title, type, starts_at, all_day, rrule?, reminder_offset_minutes?}` **IK** (주로 챗봇) | `Schedule` | 소유 | FR-046, FR-047 | 12 |
| GET | `/pets/{pet_id}/schedules/{id}` | — | `Schedule {..., rrule, rrule_text: "매월 10일"}` | 소유 | FR-047 | 12 |
| PATCH | `/pets/{pet_id}/schedules/{id}` | 시리즈 전체 수정 | `Schedule` | 소유 | FR-046 | 12 |
| DELETE | `/pets/{pet_id}/schedules/{id}` | — | 204 (시리즈 삭제) | 소유 | FR-046 | 12 |
| PATCH | `/pets/{pet_id}/occurrences/{id}` | `{scope: "this"\|"this_and_following", starts_at?, title?}` | `Occurrence` | 소유 | FR-047 | 12 |
| PUT | `/pets/{pet_id}/occurrences/{id}/status` | `{status: "planned"\|"done"\|"skipped"}` | `Occurrence` (활동·통계 변화 없음) | 소유 | FR-048 | 12 |
| PUT / DELETE | `/pets/{pet_id}/occurrences/{id}/activity` | `{activity_id}` | `Occurrence` | 소유 | FR-048 | 12 |
| GET | `/pets/{pet_id}/calendar` | `?month=2026-12` | `{days: [{date, activities: [Activity 요약], occurrences: [Occurrence 요약]}]}` | 소유 | FR-045, FR-049 | 12 |

### 2.14 통계

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/pets/{pet_id}/stats` | `?period=week\|month&date=YYYY-MM-DD` | `{range: {start, end}, has_records: bool, counts: {walk, vet, grooming}, days_without_records}` | 소유 | FR-050, FR-056 | 12 |
| GET | `/pets/{pet_id}/stats/trend` | `?type=walk&weeks=5` | `[{week_start, count}]` | 소유 | FR-050 | 12 |

### 2.15 알림

| 메서드 | 경로 | 요청 | 응답 | 인증 | 요구사항 | 단계 |
|---|---|---|---|---|---|---|
| GET | `/notifications` | cursor | `{items: [Notification {id, title, body, notify_at, read_at, email_status, target: ref}], next_cursor}` | 로그인 | FR-052 | 13 |
| GET | `/notifications/unread-count` | — | `{count}` (상단 🔔 배지) | 로그인 | FR-058 | 13 |
| POST | `/notifications/{id}/read` | — | `Notification` | 소유 | FR-052 | 13 |
| POST | `/notifications/read-all` | — | 204 | 로그인 | FR-052 | 13 |
| GET | `/notification-settings` | — | `{default_reminder, email_enabled}` | 로그인 | FR-068 (P1) | 13 |
| PUT | `/notification-settings` | 같은 모양 | 같은 모양 | 로그인 | FR-068 (P1) | 13 |

### 2.16 RAG

별도 REST 없이 챗봇 메시지 API로만 제공한다 (의도 `food_question`, `food_intake`, `disease_question`). 지식 적재는 CLI (`python -m app.knowledge.ingest`, 10단계). 응답 카드(`answer`·`warning`)의 `sources`에 출처 기관·URL·이용 허락·검수자·자료 기준일·`is_sample`을 넣고, `fields`에 `reference_date`, `is_sample`, 음식이면 `severity`(danger/caution/safe/unknown), 섭취 경고면 `repeat`을 넣는다 (FR-053~055, NFR-021).

## 3. 프론트 목업(`frontend/app/_mock`)과 다른 점

목업은 화면용 정적 데이터라 API와 모양이 다르다. 연동할 때 프론트 타입을 아래 API 모양으로 바꿔야 한다 (팀 규칙: 프론트가 임의로 형태를 바꾼 타입을 만들지 않는다).

### 3.1 공통

| # | 목업 | API | 비고 |
|---|---|---|---|
| C1 | 필드명이 camelCase (`ageUnit`, `takenAt`, `activityId`, `photoIds`, `visitId` 등) | snake_case | 팀 AGENTS.md 규칙 |
| C2 | id가 `"a1"`, `"p1"` 같은 짧은 문자열 | UUID | |
| C3 | 화면 문구용 한국어 값이 데이터에 섞임 (`slot: "오후"`, `kind: "접종"`, `type: "증상"`, `repeat: "매월 10일"`) | 영문 enum 값 (`afternoon`, `vaccination`, `symptom`, RRULE) + 표시 문구는 프론트 라벨 맵 또는 서버의 `*_text` 필드 | |
| C4 | 상세 링크(`href`)를 데이터에 저장 | 참조 `{type, id, date}`만 반환 | 주소 규칙은 프론트 책임 |
| C5 | 요구사항 ID 주석이 구 문서 번호 | v2.9 번호 | D-25 |
| C6 | 날짜·시각이 `"2026-12-09 20:00"` 같은 자유 형식 | ISO 8601 + 오프셋 | |

### 3.2 도메인별

| # | 목업 타입 | 차이 | API 쪽 처리 |
|---|---|---|---|
| P1 | `Pet` | id 없음, `birth` → `birth_date`, `ageBaseDate` → `age_reference_date`, `age` → `age_value` | 나이 표시 문자열은 서버가 `display_age`로 계산해서 준다 (Q-06 규칙을 한 곳에서) |
| P2 | `Pet.status` (`living`/`moved`/`deceased`) | P2 기능 | P0/P1 API에서 노출하지 않는다. 목업의 상태 변경·영구 삭제·🌈 표시 UI도 P2까지 숨김 필요 |
| A1 | `Activity.category` | `type` | 값은 같음 (`walk`, `vet`, `grooming`) |
| A2 | `Activity.date` 하나 | `occurred_on` + `date_source` + `posted_at` + 선택 `occurred_at` | 목업 사진에는 `dateSource`가 있지만 활동에는 없음. 활동도 게시일 기본값 출처가 필요 (FR-026, NFR-011) |
| A3 | `Activity.slot` (`"오후"` 또는 null) | `time_of_day` (`morning`/`afternoon`/`evening`/null) | |
| A4 | `Activity.source` (`text`/`voice`) | `input_source` | |
| A5 | `Activity`에 태그·설명·사진 없음 | `tags[]`, `description`, `photo_ids[]` 포함 | 캘린더 상세·다이어리 근거 모달에서 필요 |
| S1 | `Schedule` 하나에 시리즈와 회차가 섞임 (`id`가 회차마다 다름, `repeat` 문구) | `Schedule`(시리즈, `rrule`) + `Occurrence`(회차, `status`, `activity_id`) | 캘린더 API는 회차를 돌려준다. 회차 수정 범위(`this`/`this_and_following`) 필요 |
| S2 | `Schedule.category`에 `health` 포함 | `schedules.type`은 `health`, `other` 허용. **활동 type에는 없음** | 통계 3종과 섞이지 않게 |
| S3 | `Schedule.time` (`"20:00"` 또는 null) + `date` | `starts_at` timestamptz + `all_day` | |
| PH1 | `Photo.date` | `activity_date` | |
| PH2 | `Photo.takenAt`이 날짜 문자열 | `taken_at` timestamptz (EXIF 시각) | 화면은 날짜만 표시 |
| PH3 | `hue`, `scene` (플레이스홀더) | `url`, `thumbnail_url` (짧은 만료 서명 URL) | |
| PH4 | `activityId` | `activity: {type, id, date} \| null` | |
| W1 | `Weight.kg`, `Weight.date` | `weight_kg`, `measured_on` | |
| W2 | `Weight.source` (`chat`/`document`) | 같음 + `medical_visit_id` | 진단서 추출 몸무게의 출처 진료 연결 (NFR-014) |
| M1 | `MedicalVisit.kind` 한국어 | `consultation`/`test`/`prescription`/`vaccination` | |
| M2 | `MedicalVisit.items: string[]` | `items: [{label, value}]` 검토. 진단서 추출 결과와 같은 모양으로 맞출지 9단계에서 결정 | |
| HP1 | `HealthProfile` 값이 문자열이고 `""` = 미기록, `"없음 (보호자 확인)"` = 없음 | `neutered`: `yes`/`no`/null, `allergies`·`conditions`: null = 미기록, 명시적 "없음" 값 구분 | NFR-018 |
| HN1 | `HealthNote.type` 한국어, `date`, `visitId` | `kind`, `noted_on`, `medical_visit_id` | |
| D1 | `Diary.from`/`to`/`created` | `period_start`/`period_end`/`created_at` | |
| D2 | `Diary.body: [{text, activityId, photoId}]` — 근거가 활동 하나로만 | `paragraphs: [{text, sources: [ref]}]`, 근거는 활동·건강 메모·진료 기록·몸무게 여러 개 가능 | 확정 기록 전체가 근거 (FR-039) |
| D3 | `Diary.photoIds`가 사진첩 원본 id를 가리킴 | `photos: [{id, url}]`는 **다이어리 사본** id | 원본 삭제 후에도 보여야 함 (FR-022) |
| D4 | 초안 상태 없음 | `status: draft \| approved`. 목록 API는 승인된 것만 | |
| CH1 | `chatSessions.group` ("오늘", "이번 주") | 서버는 `last_message_at`만 준다 | 묶음은 프론트에서 계산 |
| N1 | `AppNotification.mail` (`sent`/`failed`) | `email_status` (`none`/`pending`/`sent`/`failed`/`cancelled`) | 이메일 미등록 사용자는 `none` |
| N2 | `AppNotification.at` 자유 형식, `href` | `notify_at` ISO, `target` 참조 | |
| AC1 | `accountEmail` 하나 | `login_email`(없을 수 있음, 소셜 전용 회원) + `notification_email` + `notification_email_verified` + `has_password` + `identities[]` | 화면설계서 SCR-13 v2.9는 Google·카카오 provider와 알림용 이메일을 분리하며 OAuth는 15단계에서 연동 |
| PS1 | `photoSearch.parseQuery`가 프론트에서 조건 해석 | 서버가 해석하고 `conditions: [{kind, value, label}]` 반환. `kind`에 `date_range`, `tag`, `place_word` 등 추가 가능 | 목업 주석에도 "실제 해석은 백엔드" |

### 3.3 v2.9 화면설계서 반영 항목

| # | 화면설계 확정 | API 반영 |
|---|---|---|
| V1 | 로그인은 Google·카카오만 제공하고 연결·자동 병합을 하지 않는다 | OAuth provider 연동은 15단계에서 구현 예정 |
| V2 | 사진·다이어리 공유는 선택 내용을 미리 보여주고 7일 고정으로 만료한다 | 새 공유 API 요청은 7일만 허용 |
| V3 | 일정 알림은 당일 오전 6시(KST) 고정이다 | 알림 설정 API는 시각 변경을 거부한다 |
| V4 | 건강 PDF는 기간을 선택하고 기록이 없으면 만들 수 없다 | `/health/export.pdf`에 `date_from`, `date_to` 전달 |
| V5 | 음성은 최대 30초이며 전사문을 확인한 뒤 제출한다 | `/voice-transcriptions`는 30초 상한. 실시간 전사는 기술 검증 대기 |
| V6 | 나이는 생년월일 또는 입력 나이 기준, 입양일은 선택이다 | Pet API에 `birth_date`, `adoption_date`, `display_age` 포함 |
