# 크럼비 도메인 모델·ERD (P0 + P1)

- 기준: 기획서 v2.9 6.3절, 3장, 6.1.1절. 결정 사항은 DECISIONS.md를 따른다.
- 공통 규칙
  - 기본 키는 모두 `id uuid` (UUID v7, D-15). 시각은 `timestamptz`(UTC), 날짜만 있는 값은 `date` (D-14).
  - 모든 테이블에 `created_at`, `updated_at`이 있다 (아래 다이어그램에서는 생략).
  - 개인 데이터 테이블은 모두 `user_id`와 `pet_id`를 가진다. 계정당 반려동물이 1마리여도 `pet_id`를 넣어 P3 다중 반려동물을 마이그레이션으로 처리할 수 있게 한다.
  - enum은 `text + CHECK` (D-22).
  - 하드 삭제 + cascade (D-20). 파일은 DB cascade로 지워지지 않으므로 서비스·탈퇴 작업이 저장소에서 따로 지운다.

## 1. 테이블 목록과 생성 단계

| 엔티티 | 테이블 | 스키마 | 생성 단계 | 요구사항 | 비고 |
|---|---|---|---|---|---|
| User | `users` | public | 3 | FR-001~003, NFR-015 | `pet_registered_at`로 등록 이력 (D-24) |
| AuthIdentity | `auth_identities` | public | 3 | FR-001, FR-005~007 | provider: `password`/`kakao`/`google`. 소셜 연결 로직은 15단계 |
| *(추가)* AuthSession | `auth_sessions` | public | 3 | FR-002 | 리프레시 토큰 해시, 회전, 폐기 |
| *(추가)* EmailVerification | `email_verifications` | public | 3 | FR-007 | 알림용 이메일 확인 토큰 |
| Pet | `pets` | public | 4 | FR-004, FR-008 | `user_id` 유니크 (1마리) |
| Conversation | `conversations` | public | 6 | FR-010~012, FR-060 | 대화 상태 머신 `state`, `pending_payload` |
| Message | `messages` | public | 6 | FR-011, FR-060 | |
| *(추가)* IdempotencyKey | `idempotency_keys` | public | 6 | NFR-013, NFR-029 | D-18 |
| Activity | `activities` | public | 6 | FR-024~027, FR-050 | 통계 원천 |
| ActivityTag | `activity_tags` | public | 6 | FR-018 | |
| Photo | `photos` | public | 7 | FR-016, FR-019~022, FR-064, FR-065 | 활동 연결은 `activity_id` |
| PhotoTag | `photo_tags` | public | 7 | FR-017, FR-018 | |
| Attachment | `attachments` | public | 7 | FR-015 | 메시지 ↔ 사진 / 임시 문서 |
| *(추가)* ShareLink | `share_links` | public | 7 (다이어리 대상 컬럼은 11) | FR-023, FR-044 | 기획서 6.3 목록에 없지만 공유 링크 만료·해제에 필요 |
| PhotoSearchState | `photo_search_states` | public | 8 | FR-062 | 대화당 1행 |
| *(추가)* HealthProfile | `health_profiles` | public | 9 | FR-030 | Q-17 |
| WeightMeasurement | `weight_measurements` | public | 9 | FR-028, FR-031, FR-032 | |
| HealthNote | `health_notes` | public | 9 | FR-012, FR-028, FR-034 | |
| MedicalVisit | `medical_visits` | public | 9 | FR-033, FR-035, FR-036 | 승인된 문서만 |
| TempDocument | `temp_documents` | public | 9 (음성은 14에서 `kind=audio` 사용) | FR-013~015, FR-029, NFR-005, NFR-007 | 원본 파일은 임시 영역 |
| Job | `jobs` | public | 9 (워커 도입) | NFR-026, NFR-030 | ARCHITECTURE.md 6장 |
| KnowledgeDocument | `knowledge_documents` | **knowledge** | 10 | FR-053~055, NFR-021 | 개인 데이터 없음 |
| KnowledgeChunk | `knowledge_chunks` | **knowledge** | 10 | NFR-021, NFR-022 | `embedding vector(N)` |
| GuidanceEvent | `guidance_events` | public | 10 | FR-054, NFR-024 | 사용자 데이터라 public (D-21) |
| Diary | `diaries` | public | 11 | FR-038~043 | draft / approved |
| DiaryPhoto | `diary_photos` | public | 11 | FR-040, FR-042, FR-067 | 독립 파일 사본 |
| Schedule | `schedules` | public | 12 | FR-046, FR-047 | RRULE (D-13) |
| ScheduleOccurrence | `schedule_occurrences` | public | 12 | FR-047, FR-048 | 회차별 상태 |
| Notification | `notifications` | public | 13 | FR-051, FR-052 | 인앱 수신함 |
| NotificationSetting | `notification_settings` | public | 13 | FR-068 | P1, 사용자당 1행 |
| *(추가)* OutboundEmail | `outbound_emails` | public | 13 | FR-051, NFR-025 | 메일 큐. 3단계 인증 메일은 Mailer로 바로 보내고 13단계에서 큐로 옮긴다 |

`*(추가)*` 표시는 기획서 6.3 목록에 없지만 요구사항을 만족하려면 필요한 테이블이다.

## 2. ERD

### 2.1 계정·반려동물·대화·기록·사진

```mermaid
erDiagram
  users ||--o{ auth_identities : "로그인 수단"
  users ||--o{ auth_sessions : "리프레시 토큰"
  users ||--o{ email_verifications : "알림 이메일 확인"
  users ||--o| pets : "0..1 (P0~P2)"
  users ||--o{ idempotency_keys : ""
  users ||--o{ conversations : ""
  pets ||--o{ conversations : ""
  conversations ||--o{ messages : ""
  conversations ||--o| photo_search_states : "P1"
  messages ||--o{ attachments : ""
  attachments }o--o| photos : "사진 첨부"
  attachments }o--o| temp_documents : "진단서·음성 첨부"
  pets ||--o{ activities : ""
  messages |o--o{ activities : "출처 메시지"
  activities ||--o{ activity_tags : ""
  activities |o--o{ photos : "연결 활동"
  pets ||--o{ photos : ""
  photos ||--o{ photo_tags : ""
  photos |o--o{ share_links : "공유 대상"

  users {
    uuid id PK
    citext login_email UK "nullable, 이메일 가입자만"
    text display_name
    citext notification_email "nullable"
    timestamptz notification_email_verified_at "nullable"
    timestamptz pet_registered_at "등록 이력 NFR-015"
    text status "active | deleting"
    timestamptz login_blocked_at "탈퇴 즉시 차단"
  }
  auth_identities {
    uuid id PK
    uuid user_id FK
    text provider "password | kakao | google"
    text provider_user_id "UK(provider, provider_user_id)"
    text password_hash "provider=password만"
    citext email "참고용, 병합 키 아님"
    timestamptz linked_at
  }
  auth_sessions {
    uuid id PK
    uuid user_id FK
    text refresh_token_hash UK
    uuid family_id "회전 체인"
    timestamptz expires_at
    timestamptz revoked_at
  }
  email_verifications {
    uuid id PK
    uuid user_id FK
    citext email
    text token_hash UK
    timestamptz expires_at
    timestamptz used_at
  }
  pets {
    uuid id PK
    uuid user_id FK "UK: 계정당 1마리"
    text name
    text species "dog | cat"
    int age_value
    text age_unit "year | month"
    date age_reference_date
    date birth_date "nullable"
    text profile_photo_key "nullable"
    text status "living (P2 전까지 고정, 비노출)"
  }
  idempotency_keys {
    uuid id PK
    uuid user_id FK
    text key "UK(user_id, key)"
    text request_hash
    int status_code "처리 중이면 null"
    jsonb response_body
    timestamptz expires_at
  }
  conversations {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    text title
    text state "idle | awaiting_clarification | awaiting_document_review | ..."
    jsonb pending_payload "되묻는 중인 추출 초안"
    timestamptz last_message_at
  }
  messages {
    uuid id PK
    uuid conversation_id FK
    uuid user_id FK
    text role "user | assistant"
    text content
    text input_source "text | voice"
    jsonb result "저장 결과 카드 참조 {type,id}"
    text intent "nullable"
  }
  attachments {
    uuid id PK
    uuid message_id FK
    uuid user_id FK
    text kind "photo | document | audio"
    uuid photo_id FK "nullable"
    uuid temp_document_id FK "nullable"
  }
  activities {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    uuid source_message_id FK "nullable"
    text type "walk | vet | grooming"
    text title
    text description
    text raw_text "사용자 원문"
    date occurred_on "활동일"
    text date_source "user | posting_default"
    text time_of_day "morning | afternoon | evening | null"
    timestamptz occurred_at "명시한 실제 시각, nullable"
    timestamptz posted_at "게시일"
    text input_source "text | voice"
  }
  activity_tags {
    uuid id PK
    uuid activity_id FK
    uuid user_id FK
    text tag "UK(activity_id, tag)"
    text origin "auto | manual"
  }
  photos {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    uuid activity_id FK "nullable"
    text storage_key
    text thumbnail_key
    text mime_type
    int width
    int height
    timestamptz taken_at "nullable, EXIF 참고값(P1)"
    date activity_date
    text activity_date_source "user | posting_default"
    timestamptz posted_at
    text comment "빈 값 허용"
  }
  photo_tags {
    uuid id PK
    uuid photo_id FK
    uuid user_id FK
    text tag "UK(photo_id, tag)"
    text origin "auto | manual"
  }
  share_links {
    uuid id PK
    uuid user_id FK
    uuid photo_id FK "nullable"
    uuid diary_id FK "nullable, 11단계"
    text token_hash UK
    jsonb shared_fields "공개할 항목"
    timestamptz expires_at
    timestamptz revoked_at
  }
  photo_search_states {
    uuid id PK
    uuid conversation_id FK "UK"
    uuid user_id FK
    jsonb conditions "타입 있는 필터"
    uuid_array result_photo_ids "FK 없음, 읽을 때 삭제분 제외"
  }
```

### 2.2 건강·지식·다이어리·일정·알림·작업

```mermaid
erDiagram
  pets ||--o| health_profiles : ""
  pets ||--o{ weight_measurements : ""
  pets ||--o{ health_notes : ""
  pets ||--o{ medical_visits : ""
  medical_visits |o--o{ health_notes : "연결 (선택)"
  medical_visits |o--o{ weight_measurements : "진단서 추출 출처"
  users ||--o{ temp_documents : ""
  temp_documents |o--o| medical_visits : "승인 결과 (원본은 폐기)"
  knowledge_documents ||--o{ knowledge_chunks : ""
  users ||--o{ guidance_events : ""
  knowledge_documents |o--o{ guidance_events : "근거"
  pets ||--o{ diaries : ""
  diaries ||--o{ diary_photos : "독립 사본"
  diaries |o--o{ share_links : "공유 대상"
  pets ||--o{ schedules : ""
  schedules ||--o{ schedule_occurrences : ""
  schedule_occurrences }o--o| activities : "완료 회차 연결 (선택)"
  users ||--o{ notifications : ""
  schedule_occurrences |o--o{ notifications : ""
  users ||--o| notification_settings : "P1"
  users ||--o{ outbound_emails : ""
  notifications |o--o{ outbound_emails : ""

  health_profiles {
    uuid id PK
    uuid pet_id FK "UK"
    uuid user_id FK
    text neutered "yes | no | null(미기록)"
    text allergies "null=미기록, 'none'=확인 후 없음"
    text conditions "null=미기록"
  }
  weight_measurements {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    date measured_on
    numeric weight_kg
    text source "chat | document"
    uuid medical_visit_id FK "nullable"
    uuid source_message_id FK "nullable"
    text raw_text
  }
  health_notes {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    date noted_on
    text kind "symptom | medication | other"
    text text
    uuid medical_visit_id FK "nullable"
    uuid source_message_id FK "nullable"
  }
  medical_visits {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    date visited_on
    text hospital_name
    text kind "consultation | test | prescription | vaccination"
    text summary
    jsonb items "승인된 항목만"
    timestamptz approved_at
    text created_via "document"
  }
  temp_documents {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    text kind "medical_document | audio"
    text status "uploaded | processing | review | approved | rejected | failed | expired"
    text storage_key "처리 후 삭제"
    jsonb draft "마스킹된 추출 초안, 승인·폐기 시 삭제"
    timestamptz expires_at
  }
  knowledge_documents {
    uuid id PK
    text source_org
    text source_url
    text license_note "이용 허락"
    text species "dog | cat | both"
    text category "food | disease"
    text food_name "nullable"
    text disease_name "nullable"
    text review_status "reviewed | pending"
    text reviewed_by
    date reviewed_at
    date source_updated_on "자료 기준일"
  }
  knowledge_chunks {
    uuid id PK
    uuid document_id FK
    int chunk_index
    text content
    vector embedding "vector(EMBEDDING_DIM)"
    jsonb metadata
  }
  guidance_events {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    uuid message_id FK "nullable"
    uuid knowledge_document_id FK "nullable"
    text kind "food_warning | food_answer | disease_answer"
    text dedupe_key "UK: 같은 섭취 사건 1회"
  }
  diaries {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    date period_start
    date period_end
    text topic "nullable"
    text title
    jsonb body "문단 + 근거 참조"
    text status "draft | approved"
    uuid_array source_record_refs "근거 기록 참조, FK 없음"
    timestamptz approved_at
  }
  diary_photos {
    uuid id PK
    uuid diary_id FK
    uuid user_id FK
    uuid source_photo_id FK "nullable, 원본 삭제 시 null"
    text storage_key "diary 영역 사본"
    int position
  }
  schedules {
    uuid id PK
    uuid user_id FK
    uuid pet_id FK
    text title
    text type "walk | vet | grooming | health | other"
    timestamptz starts_at
    bool all_day
    text rrule "nullable"
    text timezone "Asia/Seoul"
    int reminder_offset_minutes "nullable=기본값"
    date generated_until
  }
  schedule_occurrences {
    uuid id PK
    uuid schedule_id FK
    uuid user_id FK
    uuid pet_id FK
    timestamptz original_start "UK(schedule_id, original_start)"
    timestamptz starts_at "회차별 수정 반영"
    text title_override "nullable"
    text status "planned | done | skipped"
    uuid activity_id FK "nullable"
    timestamptz remind_at
  }
  notifications {
    uuid id PK
    uuid user_id FK
    uuid occurrence_id FK "nullable"
    text title
    text body
    jsonb target "{type, id, date}"
    timestamptz notify_at
    timestamptz read_at
    text dedupe_key UK
  }
  notification_settings {
    uuid id PK
    uuid user_id FK "UK"
    text default_reminder "at_time | 1h_before | day_before_20"
    bool email_enabled
  }
  outbound_emails {
    uuid id PK
    uuid user_id FK
    uuid notification_id FK "nullable"
    text template "notification | verify_email"
    citext to_email
    text status "pending | sent | failed | cancelled"
    int attempts
    timestamptz send_after
    text dedupe_key UK
  }
  jobs {
    uuid id PK
    text type
    jsonb payload "id만, 개인정보 금지"
    uuid subject_user_id "FK 없음, 탈퇴 감사용"
    text status "queued | running | succeeded | failed | dead"
    int attempts
    int max_attempts
    timestamptz run_after
    timestamptz locked_until
    text dedupe_key UK
    text last_error "요약만"
  }
```

## 3. 업무 규칙이 걸린 제약

| 규칙 | DB 제약 | 요구사항 |
|---|---|---|
| 계정당 반려동물 1마리 | `UNIQUE(pets.user_id)` | FR-004 |
| 반려동물 재등록 차단 (P2 삭제 후) | 서비스 검사: `users.pet_registered_at IS NOT NULL`이면 거절 | NFR-015 |
| 소셜 ID는 한 계정에만 | `UNIQUE(auth_identities.provider, provider_user_id)` | FR-006, FR-007 |
| 계정당 비밀번호 수단 1개 | `UNIQUE(user_id) WHERE provider='password'` | FR-001 |
| 재시도 중복 방지 | `UNIQUE(idempotency_keys.user_id, key)` | NFR-013 |
| 같은 섭취 사건 경고 1회 | `UNIQUE(guidance_events.dedupe_key)` | NFR-024 |
| 회차 중복 생성 방지 | `UNIQUE(schedule_occurrences.schedule_id, original_start)` | FR-047 |
| 알림·메일 중복 방지 | `UNIQUE(notifications.dedupe_key)`, `UNIQUE(outbound_emails.dedupe_key)` | NFR-025 |
| 공유 대상은 하나 | `CHECK (num_nonnulls(photo_id, diary_id) = 1)` | FR-023, FR-044 |
| 통계 대상 | `activities.type IN ('walk','vet','grooming')`만 집계. `medical_visits`, `health_notes`, `schedule_occurrences`는 집계 쿼리에 포함하지 않음 | FR-050, FR-056 |
| 진료 기록은 승인 후에만 | `medical_visits`는 승인 API에서만 생성. 초안은 `temp_documents.draft` | FR-033, NFR-017 |
| 다이어리 사진은 사본 | `diary_photos.storage_key`는 `diary/` 영역의 별도 파일 | FR-022, FR-040 |

## 4. ON DELETE 규칙 (FR-059 전체 삭제 기준)

원칙: **`users` 행을 지우면 개인 데이터가 모두 cascade로 지워진다.** 그 밖의 연결은 "원본을 지워도 다른 확정 기록은 남는다"(NFR-005, NFR-012)는 기준으로 정한다.

| 참조 (자식.컬럼 → 부모) | ON DELETE | 이유 |
|---|---|---|
| 모든 테이블 `.user_id → users` | **CASCADE** | 탈퇴 전체 삭제 (FR-059) |
| 모든 개인 테이블 `.pet_id → pets` | **CASCADE** | 반려동물 영구 삭제(P2)와 탈퇴 |
| `auth_identities`, `auth_sessions`, `email_verifications` `.user_id` | CASCADE | 탈퇴 시 로그인 수단·토큰 제거 |
| `messages.conversation_id → conversations` | CASCADE | 대화 삭제 시 메시지 삭제 (FR-061) |
| `attachments.message_id → messages` | CASCADE | |
| `attachments.photo_id → photos` | SET NULL | 사진을 지워도 대화 기록은 남고 "삭제된 사진"으로 표시 |
| `attachments.temp_document_id → temp_documents` | SET NULL | 임시 문서는 처리 후 지워진다 |
| `activities.source_message_id → messages` | **SET NULL** | 대화를 지워도 확정 기록은 남는다 (NFR-005, FR-061) |
| `weight_measurements.source_message_id`, `health_notes.source_message_id` | SET NULL | 같은 이유 |
| `activity_tags.activity_id → activities` | CASCADE | |
| `photos.activity_id → activities` | SET NULL | 활동을 지워도 사진은 남는다 |
| `photo_tags.photo_id → photos` | CASCADE | |
| `share_links.photo_id → photos`, `share_links.diary_id → diaries` | **CASCADE** | 원본 삭제 시 공유 링크 즉시 무효 (FR-023, FR-044) |
| `photo_search_states.conversation_id → conversations` | CASCADE | `result_photo_ids`는 FK가 아니라 읽을 때 존재하는 사진만 반환 (FR-062) |
| `health_notes.medical_visit_id → medical_visits` | SET NULL | 진료 기록을 지워도 메모는 남고 연결만 풀린다 (화면설계서 SCR-07) |
| `weight_measurements.medical_visit_id → medical_visits` | SET NULL | 측정값은 남긴다. 진료와 함께 지우려면 서비스가 명시적으로 처리 (NFR-014 정책 확인 필요) |
| `knowledge_chunks.document_id → knowledge_documents` | CASCADE | 지식 문서 교체 |
| `guidance_events.knowledge_document_id → knowledge_documents` | SET NULL | 지식 갱신과 경고 이력은 독립 |
| `guidance_events.message_id → messages` | SET NULL | |
| `diary_photos.diary_id → diaries` | CASCADE | 다이어리 삭제 시 사본 행 삭제 (파일은 서비스가 삭제, FR-042) |
| `diary_photos.source_photo_id → photos` | **SET NULL** | 원본 사진 삭제 후에도 다이어리 사본 유지 (FR-022) |
| `schedule_occurrences.schedule_id → schedules` | CASCADE | 일정 시리즈 삭제 |
| `schedule_occurrences.activity_id → activities` | SET NULL | 활동을 지워도 회차 상태는 유지 |
| `notifications.occurrence_id → schedule_occurrences` | SET NULL | 일정을 지워도 받은 알림 이력은 남는다 |
| `outbound_emails.notification_id → notifications` | SET NULL | |
| `jobs.subject_user_id` | FK 없음 | 탈퇴 삭제 작업이 사용자 행 삭제 후에도 남아야 한다. payload에 개인정보 없음 |

### 탈퇴 삭제 순서 (16단계에서 구현)

1. `users.status='deleting'`, `login_blocked_at=now()`, 모든 `auth_sessions` 폐기 → 즉시 접근 차단.
2. `outbound_emails` 중 `pending`을 `cancelled`로 바꾼다 (예약 발송 중지).
3. `account_delete` 작업을 `jobs`에 등록 (같은 트랜잭션).
4. 워커: 저장소의 `photos/{user_id}/`, `diary/{user_id}/`, `temp/{user_id}/` 접두사 삭제 → `DELETE FROM users WHERE id=...` (cascade) → 작업 `succeeded`.
5. 실패하면 재시도. 파일 삭제는 멱등이라 반복해도 안전하다.

DB cascade 대상이 아닌 것: 저장소 파일, 백업(Q-09), 외부 AI 공급자 보관분(NFR-005 점검 대상).
