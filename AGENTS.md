# 크럼비(Crumbie) — 에이전트 공통 지침

이 파일은 Claude Code와 Codex가 함께 읽는 **단일 기준 지침**입니다.
Claude Code는 `CLAUDE.md`의 `@AGENTS.md` 한 줄로 이 파일을 읽습니다. 지침은 AGENTS.md에만 쓰고 CLAUDE.md에 내용을 복제하지 마세요.
영역별 세부 규칙은 `backend/AGENTS.md`, `frontend/AGENTS.md`에 있고, 해당 폴더 작업 시 그 규칙이 이 파일보다 우선합니다.

## 프로젝트

- 반려동물 성장기록 서비스 "크럼비". 기획·요구사항: `docs/planning/크럼비_팀헬퍼_프로젝트기획서_요구사항포함.md`
- 요구사항은 ID(FR-xxx, NFR-xxx)로 참조한다. 기획서에 없는 기능을 임의로 추가하지 않는다.

## 구조와 명령어

| 영역 | 스택 | 검사 명령 (CI와 동일) |
|---|---|---|
| `backend/` | Python 3.12, FastAPI, Pydantic, pytest | `cd backend && pytest -q` |
| `frontend/` | Node 22, Next.js 16, React 19, TypeScript | `cd frontend && npm run build` |
| 통합 | Docker Compose | `docker compose up --build -d` |

- 작업을 끝냈다고 보고하기 전에 자기 영역의 검사 명령을 실행해 통과시킨다. 실패하면 실패했다고 그대로 보고한다.
- CI 설정: `.github/workflows/ci.yml` (push/PR to `main`, `dev`)

## Git 규칙

- `main`, `dev`에 직접 커밋·푸시하지 않는다. 모든 변경은 PR로 `dev`에 머지한다. `main`은 릴리스용이다.
- 이슈 1개 = 브랜치 1개 = PR 1개. 한 PR에 여러 기능을 섞지 않는다.
- 브랜치 이름: `feature/<영역>-<이슈번호>-<기능>`, `fix/<영역>-<이슈번호>-<내용>`, `docs/<내용>` (영역: `be`, `fe`, `infra`)
  - 예: `feature/be-23-diary-api`, `fix/fe-31-photos-filter`
- 작업 시작 전과 PR 올리기 전에 최신 `dev`를 rebase한다.
- PR은 작게 유지한다 (변경 300줄 이내 권장, lock 파일 제외).
- 커밋 메시지: `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`, `refactor: ...`, `chore: ...` (설명은 한국어 가능)
- PR 설명에 관련 요구사항 ID와 실행한 검사 명령·결과를 적는다.
- 여러 에이전트를 한 PC에서 동시에 돌릴 때는 `git worktree`로 작업 폴더를 분리한다.

## 영역 소유권 (충돌 방지)

- 이슈의 수정 범위 밖 파일은 수정하지 않는다. 다른 영역 변경이 필요하면 직접 고치지 말고 PR 설명이나 이슈에 요청으로 남긴다.
- 아래 **공용 파일**은 팀장만 수정하거나, 그 변경만 담은 별도 PR로 올린다:
  - `frontend/package.json`, `frontend/package-lock.json`, `backend/requirements*.txt`
  - `docker-compose.yml`, `*/Dockerfile`, `.github/`, `.env.example`
  - `frontend/app/layout.tsx`, `frontend/app/(app)/layout.tsx`, `frontend/app/_components/` 공용 컴포넌트
  - `frontend/themes/` 디자인 토큰
  - DB 스키마·마이그레이션, 공용 타입·API 스키마
  - 이 지침 파일들 (`AGENTS.md`, `CLAUDE.md`)
- 하지 않는다: 의존성 추가·업그레이드(필요하면 제안만), `.env` 수정·커밋, 저장소 전체 포맷팅, 관련 없는 파일 리팩터링·이름 변경, 다른 사람 브랜치에 푸시.

### 담당 배정: 이슈 단위

담당 영역은 고정 표가 아니라 **GitHub 이슈**로 정한다.

- 모든 작업은 이슈에서 시작한다. 이슈 없이 코드를 바꾸지 않는다 (오타 수준 제외).
- **예외: `docs/` 폴더 문서의 추가·수정은 이슈 없이 진행한다.** 브랜치는 `docs/<내용>`, PR 설명에 무엇을 바꿨는지만 적는다. `docs/` 밖의 파일(`README.md`, `AGENTS.md`, 코드 등)을 함께 바꾸면 이 예외가 적용되지 않는다.
- 이슈마다 담당자(Assignee)는 1명이다. 이슈 본문의 **수정 범위**에 적힌 폴더·파일이 그 작업의 담당 영역이다.
- 이슈는 `.github/ISSUE_TEMPLATE/`의 템플릿으로 만든다.
- 작업을 시작할 때 사용자가 이슈 번호를 알려준다. 에이전트는 다음 순서로 작업한다.
  1. 이슈 내용을 읽는다 (`gh issue view <번호>`). 이슈 번호를 모르면 작업 전에 사용자에게 묻는다.
  2. 수정 범위에 있는 파일만 수정한다.
  3. 범위 밖 수정이 필요하면 멈추고 사용자에게 알린다. 직접 고치지 않는다.
- 브랜치 이름에 이슈 번호를 넣는다: `feature/<영역>-<번호>-<기능>` (예: `feature/be-23-diary-api`)
- PR 설명에 `Closes #<번호>`를 적어 이슈와 연결한다.
- 같은 폴더를 수정 범위로 가진 이슈가 이미 진행 중이면 새 이슈를 시작하기 전에 팀장과 조율한다.
- 공용 파일이 수정 범위에 들어가는 이슈는 팀장이 담당하거나 팀장 승인을 받는다.

## API 계약 (FE ↔ BE)

- 기준은 FastAPI가 생성하는 OpenAPI 스키마(`http://localhost:8000/docs`, `/openapi.json`)다.
- 모든 엔드포인트는 Pydantic 요청·응답 모델을 명시한다 (`dict` 그대로 반환 금지).
- API를 추가하거나 바꿀 때는 **계약(스키마) PR을 먼저** 올려 합의·머지한 뒤 구현한다. 응답 형태를 추측해서 구현하지 않는다.
- 기존 응답 필드의 이름·타입 변경, 삭제는 하위 호환을 깨므로 팀장 확인 후 진행한다.
- 백엔드가 준비되기 전에는 프론트엔드에서 `frontend/app/_mock/` 데이터를 쓴다.
- 경로 규칙: `/api/v1/<리소스 복수형>` (예: `/api/v1/pets/{pet_id}/diaries`), JSON 필드는 `snake_case`, 날짜는 ISO 8601.

## 보안·데이터

- 비밀값(API 키, DB 비밀번호)은 코드·로그·커밋에 넣지 않는다. 새 환경변수는 `.env.example`에 키 이름만 추가한다 (공용 파일 규칙 적용).
- 개인 기록을 다루는 모든 API는 로그인 여부와 계정 소유자 여부를 검사한다. 다른 계정의 기록 접근은 거절한다 (NFR-001, NFR-004). 가족 공동 관리 권한은 P2이므로 구현하지 않는다 (FR-068, FR-069, NFR-041).
- 진단서 원본 등 민감 파일은 처리 후 폐기하고 로그에 내용을 남기지 않는다 (기획서 3.4, NFR-002, NFR-007).

## 완료 기준

1. 자기 영역 검사 명령 통과 (backend: `pytest -q`, frontend: `npm run build`)
2. 새 API에는 pytest 테스트를 추가했다
3. 이슈의 수정 범위와 공용 파일 규칙을 지켰다
4. PR 설명에 `Closes #<이슈번호>`, 요구사항 ID, 변경 요약, 검사 결과를 적었다 (`docs/`만 바꾼 PR은 변경 요약만)
