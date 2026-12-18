# 크럼비 백엔드 개발 환경 구성 가이드

> 이 문서는 프로토타입을 만들면서 단계마다 채워진다. 처음 보는 팀원이 위에서부터 그대로 따라 하면 테스트 통과까지 갈 수 있어야 한다.
> 마지막 검증 단계: 5단계 (2026-12-17). Linux·Python 3.12에서 pytest·ruff·Alembic·오프라인 AI 평가 확인. 실제 OpenAI 호출과 Windows Docker 확인은 대기 (8.3절).

## 1. 사전 준비

### 1.1 필요한 도구

| 도구 | 버전 | 용도 | 확인 명령 | 정상 출력 예 |
|---|---|---|---|---|
| Git | 2.40 이상 | 코드 관리 | `git --version` | `git version 2.xx.x.windows.1` |
| WSL 2 | — | Docker Desktop 실행 기반 | `wsl --status` | `기본 버전: 2` |
| Docker Desktop | 4.x 최신 (Compose v2 포함) | Postgres·Mailpit·백엔드 컨테이너 | `docker --version`, `docker compose version` | `Docker version 2x.x.x`, `Docker Compose version v2.x.x` |
| Python | **3.12.x** | 백엔드 로컬 실행·테스트 | `py -3.12 --version` | `Python 3.12.x` |
| Node.js (프론트 실행 시) | **22.x** | 프론트엔드 | `node --version` | `v22.x.x` |
| VS Code (선택) | 최신 | 편집기 | `code --version` | |

- Python은 3.12를 쓴다. 3.13 이상만 있으면 일부 패키지 휠이 없을 수 있다. 여러 버전이 깔려 있어도 `py -3.12`로 고를 수 있다.
- Node는 팀 CI와 같은 22를 쓴다. 다른 버전이 이미 있으면 nvm-windows로 바꿔 쓴다.

### 1.2 설치 (Windows, PowerShell)

관리자 권한 PowerShell에서 실행한다. `winget`은 Windows 10 21H2 이상·Windows 11에 기본으로 있다.

```powershell
# 1) WSL 2 (Docker Desktop에 필요). 설치 후 재부팅
wsl --install

# 2) Git
winget install --id Git.Git -e

# 3) Docker Desktop. 설치 후 Docker Desktop을 한 번 실행해 "Engine running" 상태 확인
winget install --id Docker.DockerDesktop -e

# 4) Python 3.12
winget install --id Python.Python.3.12 -e

# 5) Node.js 22 (nvm-windows로 설치)
winget install --id CoreyButler.NVMforWindows -e
# 새 PowerShell 창을 연 뒤
nvm install 22
nvm use 22
```

설치가 끝나면 **새 PowerShell 창**을 열어 1.1의 확인 명령을 모두 실행한다. 명령을 찾을 수 없다고 나오면 PATH가 아직 반영되지 않은 것이므로 창을 다시 연다 (그래도 안 되면 로그아웃 후 다시 로그인).

macOS: `brew install git python@3.12 node@22` 후 Docker Desktop을 공식 사이트에서 설치한다.
Linux: 배포판 패키지로 git·python3.12를 설치하고 Docker Engine + Compose 플러그인을 설치한다.

### 1.3 설치 후 한 번만 할 설정

```powershell
# Git 사용자 정보 (커밋에 쓰임)
git config --global user.name "이름"
git config --global user.email "GitHub에 등록한 이메일"

# 줄바꿈: 저장소의 .gitattributes가 파일별로 정하므로 자동 변환을 끈다
git config --global core.autocrlf false

# PowerShell에서 venv 활성화 스크립트를 실행할 수 있게 허용 (현재 사용자만)
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

- Docker Desktop → Settings → General에서 **Use the WSL 2 based engine**이 켜져 있는지 확인한다.
- Docker Desktop → Settings → Resources에서 메모리를 4GB 이상 준다 (Postgres + 백엔드 + 워커 + 프론트 빌드).

### 1.4 포트 확인

아래 포트를 다른 프로그램이 쓰고 있으면 `.env`에서 바꾼다 (2절에서 설명).

| 포트 | 용도 |
|---|---|
| 8000 | 백엔드 API |
| 3000 | 프론트엔드 |
| 5432 | PostgreSQL (로컬에 Postgres가 설치돼 있으면 충돌하기 쉽다) |
| 1025 / 8025 | Mailpit SMTP / 웹 UI |

```powershell
# 포트를 쓰는 프로세스 확인 (아무것도 안 나오면 비어 있음)
netstat -ano | findstr ":5432"
```

## 2. 코드 받기와 환경변수

### 2.1 코드 받기

```powershell
# 팀원: 저장소를 받는다
git clone <저장소 주소> crumbie
cd crumbie

# 프로토타입 개발자: 이미 있는 폴더로 이동
cd C:\Planning\test
```

### 2.2 `.env` 만들기

```powershell
Copy-Item .env.example .env
notepad .env
```

macOS/Linux: `cp .env.example .env`

| 키 | 바꿔야 할 때 |
|---|---|
| `POSTGRES_PASSWORD` | 아무 값으로 바꿔도 된다. 단, DB를 처음 띄운 뒤에 바꾸면 접속이 안 된다 (14절 "password authentication failed") |
| `POSTGRES_PORT` | 5432를 다른 프로그램이 쓰고 있으면 `15432` 등으로 바꾼다 (1.4절) |
| `LOG_JSON` | 로그를 사람이 읽기 쉽게 보려면 `false` |
| `JWT_SECRET` | 로컬은 예시 값 그대로 써도 된다. 운영(`APP_ENV=prod`)에서는 32자 이상 임의 값이 없으면 서버가 시작되지 않는다 |
| `FRONTEND_BASE_URL` | 메일 속 링크와 사진 공유 링크의 주소. 프론트엔드 포트를 바꿨으면 같이 바꾼다 (예: `http://localhost:3001`) |
| `DEMO_USER_PASSWORD` | 데모 계정을 만들려면 값을 넣는다 (5.4절). 비워두면 만들지 않는다 |
| `OPENAI_API_KEY` | OpenAI 키. 비워두면 가짜 AI로 동작한다 (8절) |

- `.env`는 절대 커밋하지 않는다. `.gitignore`에 들어 있어서 `git status`에 나오지 않아야 정상이다.
- 백엔드는 저장소 루트의 `.env`를 읽고, `backend/.env`가 있으면 그 값이 우선한다.

## 3. Docker로 DB·메일 서버 실행

### 3.1 Docker Desktop 실행 확인

```powershell
docker info --format "{{.ServerVersion}}"
```

버전 번호가 나오면 정상이다. 오류가 나면 Docker Desktop을 실행하고 "Engine running"이 될 때까지 기다린다 (14절).

### 3.2 DB와 메일 서버만 띄우기 (백엔드를 로컬에서 실행할 때)

```powershell
docker compose up -d postgres mailpit
docker compose ps
```

정상 출력 예 (STATUS가 `healthy`):

```
NAME                 IMAGE                          SERVICE    STATUS
crumbie-mailpit-1    axllent/mailpit:v1.34.1        mailpit    Up 10 seconds (healthy)
crumbie-postgres-1   pgvector/pgvector:1.0.0-pg18   postgres   Up 10 seconds (healthy)
```

- Postgres: `localhost:5432` (또는 `.env`의 `POSTGRES_PORT`). 데이터는 Docker 볼륨 `crumbie_pgdata`에 남는다.
- Mailpit 웹 화면: http://localhost:8025 (3단계부터 인증 메일이 여기로 온다).

### 3.3 전체 실행 (백엔드·프론트엔드까지 컨테이너로)

```powershell
docker compose up --build -d
docker compose ps
```

| 확인 | 주소 | 정상 결과 |
|---|---|---|
| 백엔드 생존 | http://localhost:8000/health | `{"status":"ok"}` |
| 백엔드 준비 (DB 연결) | http://localhost:8000/health/ready | `{"status":"ok","checks":{"db":"ok"}}` |
| API 문서 (Swagger) | http://localhost:8000/docs | 서버 상태와 반려동물 건강 API가 별도 그룹으로 표시된다 |
| 프론트엔드 | http://localhost:3000 | 크럼비 화면 |
| Mailpit | http://localhost:8025 | 메일함 화면 |

PowerShell에서 확인: `Invoke-RestMethod http://localhost:8000/health/ready`

### 3.4 자주 쓰는 명령

```powershell
docker compose logs -f backend     # 백엔드 로그 보기 (Ctrl+C로 빠져나옴)
docker compose stop                # 멈추기 (데이터 유지)
docker compose down                # 컨테이너 삭제 (데이터 유지)
docker compose down -v             # 컨테이너 + DB 데이터까지 삭제 (되돌릴 수 없음)
```

- 3.3으로 백엔드 컨테이너를 띄운 상태에서 4절처럼 로컬 백엔드를 또 실행하면 8000 포트가 겹친다. `docker compose stop backend frontend`로 컨테이너 쪽을 멈춘다.

## 4. 백엔드 로컬 실행

코드를 고치면서 바로 확인할 때는 백엔드를 로컬 Python으로 실행한다. DB와 메일 서버는 3.2절로 먼저 띄운다.

### 4.1 가상환경 만들기 (처음 한 번)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

- 활성화되면 프롬프트 앞에 `(.venv)`가 붙는다. 활성화가 막히면 1.3절의 실행 정책 설정을 한다.
- macOS/Linux: `python3.12 -m venv .venv && source .venv/bin/activate`

### 4.2 실행

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
alembic upgrade head            # DB 구조를 최신으로 (처음 한 번, 그리고 마이그레이션이 추가될 때마다)
uvicorn app.main:app --reload
```

정상이면 마지막 줄에 `Uvicorn running on http://127.0.0.1:8000`이 나온다. 브라우저에서 http://localhost:8000/docs 를 연다.

- 로그는 한 줄에 하나씩 JSON으로 나온다. 모든 요청 로그에 `request_id`가 있고, 응답 헤더 `X-Request-ID`와 같다. 오류 응답 본문의 `error.request_id`로 로그를 찾을 수 있다.
- 이메일·전화번호·토큰·비밀번호는 로그에 `[REDACTED_...]`로 가려진다.
- 의존성이 바뀌면(`requirements*.txt` 변경) `pip install -r requirements-dev.txt`를 다시 실행한다.

## 5. DB 마이그레이션·시드 데이터

DB 구조(테이블·컬럼·제약조건)는 **Alembic 마이그레이션 파일**로만 바꾼다. 파일은 `backend/alembic/versions/`에 있고 단계마다 하나씩 쌓인다 (`0001_...`, `0002_...`).

- 접속 정보는 `alembic.ini`가 아니라 `.env`의 `POSTGRES_*`에서 읽는다. 앱과 마이그레이션이 항상 같은 DB를 본다.
- 백엔드 컨테이너(`docker compose up`)는 시작할 때 `alembic upgrade head`를 자동으로 실행한다.
- 아래 명령은 모두 `backend` 폴더에서 가상환경을 켠 상태로 실행한다.

### 5.1 자주 쓰는 명령

| 하고 싶은 것 | 명령 |
|---|---|
| 최신 구조로 올리기 | `alembic upgrade head` |
| 지금 DB 버전 보기 | `alembic current` |
| 마이그레이션 목록 보기 | `alembic history` |
| 하나 되돌리기 | `alembic downgrade -1` |
| 전부 되돌리기 (빈 DB) | `alembic downgrade base` |
| 모델과 DB 차이 확인 (CI용) | `alembic check` → `No new upgrade operations detected.`면 정상 |

정상 출력 예 (`alembic upgrade head`):

```
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, step 2: pgvector extension and knowledge schema
```

### 5.2 새 마이그레이션 만들기

1. 도메인 `models.py`에 모델을 추가·수정한다. 새 도메인이면 `app/models.py`에 import 한 줄을 추가한다 (안 하면 Alembic이 테이블을 못 본다).
2. 자동 생성한다. `--rev-id`는 기존 마지막 번호 + 1로 직접 준다.
   ```powershell
   alembic revision --autogenerate -m "step 3 users and auth" --rev-id 0002
   ```
   - 바뀐 게 없으면 `No model changes detected; no migration created.`가 나오고 파일을 만들지 않는다.
   - 만들어진 파일은 ruff로 자동 정리된다.
3. **생성된 파일을 반드시 열어서 확인한다.** 자동 생성이 놓치는 것: enum·CHECK 제약 변경, 컬럼 이름 변경(삭제+추가로 잘못 잡힘), 데이터 이동, 확장 기능(`vector` 타입 등).
4. 적용하고 되돌리기까지 확인한다.
   ```powershell
   alembic upgrade head
   alembic downgrade -1
   alembic upgrade head
   pytest
   ```

### 5.3 로컬 DB 초기화

데이터를 모두 지우고 마이그레이션을 처음부터 다시 적용한다. `APP_ENV=prod`에서는 실행되지 않는다.

```powershell
python -m app.scripts.reset_db --yes
```

DB 컨테이너째 지우고 싶으면 (볼륨 삭제, 되돌릴 수 없음):

```powershell
docker compose down -v
docker compose up -d postgres mailpit
alembic upgrade head
```

### 5.4 시드(데모) 데이터

```powershell
python -m app.scripts.seed
```

- 몇 번을 실행해도 결과가 같다 (이미 있으면 건너뜀).
- 데모 계정 `DEMO_USER_EMAIL`(기본 `demo@example.com`)과 반려동물 "초코"(강아지, 3세, 2023-04-02생). `.env`에 `DEMO_USER_PASSWORD`를 넣어야 만들어진다.
- 6단계부터 데모 대화 1개와 활동 3개(1주 전 병원, 3일 전 미용, 어제 저녁 공원 산책)도 만든다. 날짜는 실행한 날(한국 시간) 기준이다.
- 처음 실행하면 `demo_user: 1건 추가`, `demo_pet: 1건 추가`, `demo_chat: 4건 추가`. 다시 실행하면 모두 `0건 추가`.
- 이메일에 `.local`, `.test` 같은 예약 도메인은 쓸 수 없다 (이메일 형식 검사에서 거절됨). 예시 주소는 `example.com`을 쓴다.
- Docker로 띄운 경우: `docker compose exec backend python -m app.scripts.seed`
- 시드 함수는 `app/scripts/seed.py`의 `SEEDERS`에 추가한다. 고정된 값(데모 이메일 등)으로 먼저 찾아보고 없을 때만 넣어야 한다.

### 5.5 마이그레이션이 충돌할 때

증상: `alembic upgrade head`가 `Multiple head revisions are present`로 실패하거나, 두 파일이 같은 `down_revision`을 가진다. 두 사람(또는 두 브랜치)이 같은 번호 다음에 마이그레이션을 각각 만든 경우다.

1. `alembic heads`로 머리가 몇 개인지 본다.
2. 아직 아무 DB에도 적용하지 않은 쪽(보통 내 것)의 파일을 고친다: `revision`을 다음 번호로, `down_revision`을 상대 파일의 `revision`으로 바꾸고 파일 이름 번호도 맞춘다.
3. 내 로컬 DB에 이미 적용했다면 먼저 `alembic downgrade <상대 파일의 down_revision>`으로 되돌린 뒤 2를 하고 `alembic upgrade head`.
4. 모델은 양쪽 변경이 다 들어가 있는지 확인하고 `alembic check`로 차이가 없는지 본다.

- `alembic merge`로 머리를 합치는 방법도 있지만, 이 프로젝트는 "단계마다 하나, 순서대로" 규칙이라 번호를 다시 매기는 쪽을 쓴다.
- 이미 공유 DB(시연 서버 등)에 적용된 마이그레이션 파일은 고치지 않는다. 새 마이그레이션으로 고친다.

## 6. 테스트 실행

테스트는 별도 테스트 DB(`crumbie_test`, `.env`의 `POSTGRES_DB` + `_test`)를 쓴다. 없으면 자동으로 만든다. Postgres가 떠 있어야 한다 (3.2절).

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
```

정상 출력 마지막 줄 (7단계 기준, 건너뛴 테스트 1개는 11단계 다이어리 사본 테스트 자리):

```
=================== 417 passed, 1 skipped in 50s ====================
```

- 테스트를 시작할 때마다 테스트 DB를 지우고 다시 만든 뒤 `alembic upgrade head`까지 적용한다. 그래서 테스트 DB에 직접 넣은 데이터는 남지 않는다.
- 각 테스트는 트랜잭션 안에서 돌고 끝나면 롤백된다. 테스트끼리 데이터가 섞이지 않는다.

코드 스타일 검사 (CI와 같음):

```powershell
ruff check .            # 문제 찾기
ruff format --check .   # 포맷 확인
ruff format .           # 포맷 자동 정리
ruff check --fix .      # 고칠 수 있는 문제 자동 수정
```

API 명세 파일 다시 만들기 (`docs/api/openapi.json`):

```powershell
python -m app.scripts.export_openapi
```

- `Postgres에 연결할 수 없어요` 로 실패하면 DB가 안 떠 있거나 포트가 다른 것이다 (14절).
- CI(GitHub Actions)는 같은 Postgres 이미지를 서비스로 띄우고 `ruff check`, `ruff format --check`, `pytest`를 실행한다.

## 7. 인증 토큰으로 API 호출하기

로그인 방식은 두 가지다 (DECISIONS.md D-03).

| 쓰는 곳 | 방식 |
|---|---|
| 웹 프론트엔드 | 로그인하면 서버가 httpOnly 쿠키(`access_token`, `refresh_token`)와 `csrf_token` 쿠키를 심는다. POST·PUT·DELETE 요청에는 `csrf_token` 쿠키 값을 `X-CSRF-Token` 헤더로 같이 보내야 한다 |
| Swagger, curl, PowerShell, 테스트 | `Authorization: Bearer <access_token>` 헤더. CSRF 헤더 필요 없음 |

- 액세스 토큰은 15분, 리프레시 토큰은 14일 유효하다. `POST /api/v1/auth/refresh`(쿠키 필요)로 새 토큰을 받고, 리프레시 토큰은 그때마다 바뀐다.
- 로그아웃하면 그 세션의 토큰은 만료 전이라도 바로 막힌다. 비밀번호를 바꾸면 다른 기기의 로그인이 모두 끊긴다.
- 같은 이메일로 10분 안에 비밀번호를 5번 틀리면 10분 동안 로그인이 막힌다 (`429 login_locked`). 시간이 지나면 저절로 풀린다.

### 7.1 Swagger에서 (가장 쉬움)

1. http://localhost:8000/docs (포트를 바꿨으면 그 포트) 열기
2. `POST /api/v1/auth/signup` → **Try it out** → 아래처럼 입력 → **Execute**
   ```json
   {"email": "me@example.com", "password": "pass-1234", "password_confirm": "pass-1234"}
   ```
   이미 가입했으면 `POST /api/v1/auth/login`에 `email`, `password`만 보낸다.
3. 응답의 `access_token` 값을 복사
4. 화면 위쪽 **Authorize** 버튼 → 값 붙여넣기 (`Bearer` 글자 없이) → **Authorize**
5. 이제 자물쇠 표시가 있는 API(`GET /api/v1/me` 등)를 호출할 수 있다. 15분이 지나면 3~4를 다시 한다.

> Swagger에서 가입·로그인하면 브라우저에 쿠키도 저장된다. Authorize를 하지 않고 POST·PUT·DELETE를 부르면 쿠키 인증으로 처리돼서 `403 csrf_failed`가 난다. Authorize로 Bearer 토큰을 넣으면 된다.

### 7.2 PowerShell에서

```powershell
$base = "http://localhost:8000"
$body = @{ email = "me@example.com"; password = "pass-1234" } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri "$base/api/v1/auth/login" -ContentType "application/json" -Body $body
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Uri "$base/api/v1/me" -Headers $headers
```

macOS/Linux (curl):

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login -H 'content-type: application/json' \
  -d '{"email":"me@example.com","password":"pass-1234"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s localhost:8000/api/v1/me -H "Authorization: Bearer $TOKEN"
```

### 7.3 반려동물 등록 (Swagger)

Authorize 상태에서 `POST /api/v1/pets`:

```json
{"name": "초코", "species": "dog", "age_value": 3, "age_unit": "year", "birth_date": "2023-04-02"}
```

- `species`: `dog` / `cat`, `age_unit`: `year`(세) / `month`(개월). `birth_date`는 빼도 된다.
- 계정당 1마리만 등록된다. 두 번째는 `409 pet_already_registered`.
- 응답의 `display_age.text`("3세", "5개월")가 화면에 보여줄 나이다. 생년월일이 없으면 입력한 나이에 입력일 이후 지난 기간을 더해서 계산한다.
- 생년월일로 계산한 나이와 입력 나이가 같은 단위에서 2 이상 다르면 `422 age_birth_mismatch`.
- 수정은 `PATCH /api/v1/pets/{pet_id}`에 바꿀 항목만 보낸다. 삭제 API는 없다 (P2).

### 7.4 알림용 이메일 확인 (Mailpit)

1. `PUT /api/v1/me/notification-email` 에 `{"email": "alerts@example.com"}` (Authorize 상태에서)
2. http://localhost:8025 (Mailpit)에 `[크럼비] 알림용 이메일 주소 확인` 메일이 온다. 실제로 발송되지 않으니 아무 주소나 써도 된다
3. 메일의 **확인 코드**를 복사해서 `POST /api/v1/me/notification-email/verify` 에 `{"token": "<확인 코드>"}`로 보낸다 (프론트 확인 페이지는 아직 없다)
4. `GET /api/v1/me` 에서 `notification_email_verified: true` 확인

- 확인 코드는 24시간 동안 한 번만 쓸 수 있다. 다시 요청하면 이전 코드는 무효가 된다.
- 알림용 이메일은 로그인 이메일과 별개다. 확인해도 로그인 계정이 바뀌거나 합쳐지지 않는다 (기획서 6.1.1).

### 7.5 챗봇으로 기록 남기기 (중간발표 시연 순서)

Authorize 상태에서 순서대로 실행한다. 키가 없으면 가짜 AI(8.2절)가 키워드로 대충 답하고, 키가 있으면 실제 AI가 답한다.

1. `POST /api/v1/pets` (7.3절) — 반려동물이 없으면 대화를 만들 수 없다 (`409 pet_required`)
2. `POST /api/v1/conversations` → 응답의 `id`를 복사. `welcome.examples`가 입력 예시다
3. `POST /api/v1/conversations/{id}/messages`
   - **`Idempotency-Key` 헤더 필수**. Swagger 입력칸에 아무 UUID를 넣는다 (예: PowerShell `[guid]::NewGuid()`, 사이트 uuidgenerator.net). 요청마다 새 값을 쓴다
   - 본문: `{"content": "어제 저녁에 초코랑 공원에서 30분 산책했어"}`
   - 응답 `assistant_message.cards[0]`이 `"kind": "saved"`이고 `fields.occurred_on`이 어제(한국 시간), `time_of_day`가 `evening`이면 정상
4. 같은 요청을 **같은 키로** 한 번 더 보낸다 → 같은 응답, 응답 헤더 `idempotent-replayed: true`, 기록은 1개 그대로
5. `{"content": "다녀왔어"}` (새 키) → `"kind": "question"` 카드와 `conversation.state: awaiting_clarification`
6. `POST /api/v1/conversations/{id}/actions` (새 키) 본문 `{"action_id": "type:walk"}` → 저장 카드. 버튼 대신 메시지로 `산책이었어`라고 답해도 된다
7. `GET /api/v1/pets/{pet_id}/activities` → 저장된 활동 목록. 카드의 `refs[0].id`로 `GET/PATCH/DELETE /api/v1/pets/{pet_id}/activities/{activity_id}`

알아둘 것:

- 날짜를 말하지 않으면 입력한 날로 저장하고 `date_source: posting_default`로 표시한다. 시간대를 말하지 않으면 `time_of_day: null`이다 (추측하지 않음).
- "며칠 전", "주말"처럼 날짜가 모호하거나 미래 날짜면 날짜를 되묻는다. 답을 두 번 못 알아들으면 저장하지 않고 끝낸다.
- 일정·다이어리·음식·질병 질문·진단서는 "준비 중" 안내만 하고 아무것도 저장하지 않는다. 증상·투약·몸무게도 9단계 전까지는 저장하지 않는다.
- AI가 실패하면(`502`·`503`) 아무것도 저장되지 않는다. **같은 키로** 다시 보내면 된다.
- 사진은 7.6절처럼 먼저 올린 뒤 `photo_ids`로 보낸다. 진단서(`temp_document_id`)를 보내면 `400`이다 (9단계).

### 7.6 사진 올리고 챗봇과 연결하기 (7단계)

코드를 새로 받은 뒤에는 먼저 `docker compose up --build -d`로 이미지를 다시 만든다 (안 하면 새 API가 Swagger에 안 보인다). 반려동물 등록(7.3절)과 대화 만들기(7.5절 2번)가 끝난 상태에서 Authorize를 켜고 한다. 사진은 JPEG·PNG·WebP만, 10MB 이하다.

1. `POST /api/v1/pets/{pet_id}/photos` → Try it out
   - **`Idempotency-Key`**: 새 UUID. `files`: "Choose File"로 사진 선택 (여러 장 가능). `comment`는 비워 둬도 된다
   - 응답 `items[0]`에서 `activity_date_source`가 `posting_default`(오늘), `taken_at`이 사진을 찍은 시각(없으면 `null`), `url`이 있으면 정상
2. 응답의 `url`을 브라우저 주소창에 `http://localhost:8001` + `url` 형태로 붙여 넣는다 (포트는 `.env`의 `BACKEND_PORT`) → 사진이 보이면 정상. 주소는 15분 뒤 죽으니 목록·상세를 다시 불러서 새 주소를 받는다
3. 사진만 채팅으로 보내기: `POST /api/v1/conversations/{id}/messages` (새 키)
   `{"content": "", "photo_ids": ["<1번의 id>"]}` → "사진 1장을 사진첩에 저장했어요." 카드. 활동은 만들어지지 않는다 (`GET /pets/{pet_id}/activities` 개수 그대로)
4. 글과 함께 보내기: 사진을 하나 더 올리고 `{"content": "어제 한강에서 산책했어", "photo_ids": ["<새 id>"]}` → 저장 카드의 `refs`에 `activity`와 `photo`가 같이 있고, `GET /pets/{pet_id}/photos/{id}`에서 `activity`가 채워지고 `activity_date`가 어제다
5. 목록·수정: `GET /pets/{pet_id}/photos` (날짜 최신순, `from`·`to`·`tag` 필터), `PATCH /pets/{pet_id}/photos/{id}` `{"tags": ["한강"], "comment": "단풍"}`
   - 활동에 연결된 사진의 `activity_date`를 바꾸면 `409 confirm_activity_date_change`. `update_linked_activity`를 `true`(활동일도 변경) 또는 `false`(사진만 변경)로 같이 보내면 된다
6. 지난 활동에 연결: `PUT /pets/{pet_id}/photos/{id}/activity` `{"activity_id": "..."}`, 해제는 `DELETE` 같은 주소. 활동 목록의 `photo_ids`로 확인
7. 공유: `POST /pets/{pet_id}/photos/{id}/share-links` `{"shared_fields": ["comment"]}` → 응답 `url`은 **이때 한 번만** 보인다. 끝의 토큰으로 `GET /api/v1/public/shares/{토큰}` (Authorize 없이도 열린다) → 이미지와 고른 항목만 나온다. `DELETE /api/v1/share-links/{id}`로 해제하면 바로 404
8. 삭제: `DELETE /pets/{pet_id}/photos/{id}` → 204. 파일도 지워지고 공유 링크는 무효가 되며, 대화 기록은 남는다

알아둘 것:

- 위치(GPS)·기기 정보는 저장하지 않는다. 스마트폰으로 찍은 사진을 올려도 응답·파일 어디에도 없다 (사진 파일은 서버가 새로 만든 JPEG다).
- 이미지가 아닌 파일(이름만 `.jpg`)은 `415 unsupported_file_type`, 10MB 초과는 `413 file_too_large`, 깨진 사진은 `422 invalid_image`이고 아무것도 저장되지 않는다. 여러 장 중 하나만 문제여도 전부 저장되지 않는다.
- 사진 속 내용을 보고 태그·활동을 만들지 않는다. 태그와 코멘트는 사용자가 쓴 글에서만 온다.

### 7.7 대화 목록과 사진 검색 (8단계)

코드를 새로 받은 뒤에는 `docker compose up --build -d`를 먼저 한다 (DB 확장 `pg_trgm`은 시작할 때 마이그레이션이 만든다). 사진 몇 장을 7.6절처럼 올리고 `comment`나 `tags`(PATCH)에 "바다", "공원" 같은 말을 적어 둔 상태에서 한다. 가짜 AI(키 없음)는 "바다·공원·산책·병원·작년·올해" 같은 쉬운 말만 알아듣고, 실제 AI는 `.env`에 키를 넣어야 한다 (8절).

1. `POST /api/v1/conversations/{id}/messages` (새 키) `{"content": "바다 사진 보여줘"}` → `search_result` 카드. `refs`에 사진 id가 나오고, 같은 응답의 `conversation.photo_search`에 조건이 보인다
2. 이어서 `{"content": "그중 산책한 날만"}` → 조건에 활동 `산책`이 더해지고 결과가 줄어든다. `{"content": "태그 빼고"}` → 태그 조건이 빠진다
3. `GET /api/v1/conversations` → 방금 대화가 제목과 함께 보인다. `GET /api/v1/conversations/{id}`는 마지막 조건·결과를 그대로 준다 (다시 열기)
4. 새 대화(`POST /api/v1/conversations`)에서 `{"content": "공원 사진 보여줘"}` → 이전 대화의 "바다"가 이어지지 않는다
5. 사진 하나를 지우고(`DELETE /pets/{pet_id}/photos/{id}`) 3번을 다시 → `photo_ids`에서 빠져 있다
6. `PATCH /api/v1/conversations/{id}` `{"title": "여름 사진"}`으로 제목을 바꾸고, `DELETE /api/v1/conversations/{id}` → 204. 그 대화로 저장된 활동·사진은 `GET /pets/{pet_id}/activities`, `.../photos`에 그대로 있다

알아둘 것:

- 찾는 방법은 글자 포함 여부다. "바다"는 "바다에서"를 찾지만 "바닷가"는 못 찾는다. 사진 속 모습은 보지 않으므로 코멘트·태그·연결 활동 설명에 말이 없으면 결과는 없다.
- 결과가 없으면 "찾는 사진이 없어요" 카드가 오고 조건은 남아 있어서 "바다 말고 공원"처럼 이어 말할 수 있다.
- 메시지를 한 번도 안 보낸 대화는 목록에 나오지 않는다.

### 7.8 프론트 화면에서 확인하기 (프론트 연결)

```powershell
docker compose up --build -d
```

브라우저에서 http://localhost:3000 을 연다. 화면은 이 주소 하나만 부르고, `/api/*`는 프론트가 백엔드로 넘겨준다 (그래서 Swagger와 달리 쿠키 로그인이 자동으로 된다). 포트를 바꿨다면 `.env`의 `FRONTEND_BASE_URL`도 같이 바꾼다 (공유 링크 주소에 쓰인다).

| 순서 | 할 일 | 정상 결과 |
|---|---|---|
| 1 | 로그인 전에 주소창에 `/photos`를 연다 | 로그인 화면으로 돌아온다 |
| 2 | 회원가입 → 반려동물 등록 → 내 계정 → 반려동물 관리 | 이름·종류·나이가 보인다. 새로고침해도 그대로다 |
| 3 | 사진첩 → **사진만 올리기** → 사진 클릭 → 수정하기에서 설명 "바다", 태그를 적고 저장 | 사진이 실제 이미지로 보이고 수정이 남는다 |
| 4 | 챗봇에서 "바다 사진 보여줘" | 사진 카드가 나온다. 대화 목록에 대화가 생긴다 |
| 5 | 챗봇에서 "어제 다녀왔어" → 나오는 질문 카드의 **산책** 버튼 | 활동 저장 카드가 나온다. 수정·삭제 버튼이 동작한다 |
| 6 | 사진 상세 → **공유 링크** → 주소 복사 → 새 창에서 열기 | 설명·날짜만 보이는 공개 화면이 열린다 |
| 7 | 로그아웃 | 로그인 화면으로 가고, 다시 `/chat`을 열면 로그인 화면으로 돌아온다 |

챗봇에서 사진을 선택하면 입력창 위에 첨부 개수와 파일명이 표시된다. 각 사진의 X 버튼으로 전송 전에 뺄 수 있다.

알아둘 것:

- **홈·다이어리·건강·캘린더·통계·알림은 아직 목업**이다. 화면 위에 "아직 백엔드와 연결되지 않은 목업" 안내가 뜨고, 보이는 기록은 예시다. 해당 단계가 끝나면 하나씩 연결한다.
- 반려동물 **상태 변경·영구 삭제**, **회원 탈퇴**, **음성·진단서 첨부**는 API가 없어서 목업이다 (탈퇴 버튼은 로그아웃만 한다).
- 사진 검색창은 사진첩에서 뺐다. 챗봇에서 찾는다.
- 프론트 코드를 고친 뒤에는 `docker compose up --build -d frontend`로 다시 만든다.
- 프론트를 컨테이너 밖에서 개발할 때(`cd frontend; npm ci; npm run dev`)는 백엔드 주소를 알려줘야 한다: `$env:BACKEND_INTERNAL_URL="http://localhost:8001"` (본인의 `BACKEND_PORT`) 를 설정한 뒤 `npm run dev`. 이 값은 빌드할 때 굳어지므로 바꾸면 다시 빌드한다.

### 7.9 건강·진단서·일정·통계 확인하기 (9·12단계 + 프론트)

> 먼저 **이미지를 다시 빌드**해야 한다 (PDF용 글꼴이 추가됐다): `docker compose up --build -d`. 마이그레이션(0008~0010)은 백엔드가 시작할 때 적용된다.
> `.env`에 `FRONTEND_BASE_URL=http://localhost:3001`이 없으면 넣는다 (공유 링크용).

**건강 한 번**
1. 챗봇에 "오늘 몸무게 4.2kg" → 저장 카드. "오늘 몸무게 4.2"(단위 없음) → 단위를 붙여 달라는 안내.
2. 챗봇에 "오늘 기침을 두 번 했어" → 건강 메모 저장 + 병원 상담 안내 한 줄.
3. 챗봇 입력창의 문서 아이콘으로 아무 사진이나 올림 → "확인하러 가기" → 읽은 내용 검토 → 승인. **지금 글자 읽기는 데모용이라 사진 내용과 상관없이 샘플 진단서가 나온다.**
4. 건강관리 화면: 몸무게 표·그래프, 건강 메모, 진료 이력, 건강 프로필 수정(미기록 ↔ 없음 구분), "PDF로 내보내기" 내려받기(한글 확인).

**일정 한 번**
1. 챗봇에 "내일 오후 3시에 병원 예약", "매주 월요일 아침에 산책 일정 등록해줘".
2. 캘린더: 일정 선택 → 완료로 표시 / 건너뛰기 / 되돌리기, 수정(반복이면 "이번 회차만 / 이후 모두"), 삭제.
3. 통계: 주간·월간 횟수, "기록 없는 날", 최근 5주 산책. 일정 완료·진단서는 횟수에 안 들어가는지 확인.
4. 홈: 최근 사진·활동, 다가오는 일정.

알려진 한계: 알림은 아직 나가지 않는다(13단계), 다이어리·알림 화면은 목업, 일정 제목은 가짜 AI가 문장 전체를 쓰는 경우가 있다(실제 AI에서 확인).

## 8. AI 제공자 설정 (API 키, 가짜 제공자, 평가 실행)

AI 호출은 모두 `backend/app/ai/`를 거친다. 키가 없으면 **가짜 AI**로 동작해서, 키 없이도 서버 실행과 `pytest` 전체가 된다. 테스트는 항상 가짜 AI만 쓴다 (비용 0).

### 8.1 OpenAI 키 넣기

1. https://platform.openai.com/api-keys 에서 키를 만든다.
2. **먼저 사용 한도를 건다**: OpenAI 대시보드 Settings → Limits에서 월 한도(예: 10달러)를 설정한다.
3. `.env`에 키를 넣는다 (채팅·코드·커밋에는 절대 넣지 않는다).
   ```
   OPENAI_API_KEY=sk-...
   ```
4. 백엔드를 다시 띄운다: `docker compose up -d backend` (로컬 실행이면 uvicorn 재시작)

| 설정 | 뜻 |
|---|---|
| `LLM_PROVIDER` | `auto`(기본): 키가 있으면 OpenAI, 없으면 가짜. `fake`로 두면 키가 있어도 가짜만 쓴다 |
| `LLM_MODEL_FAST` / `LLM_MODEL_MAIN` | 분류·추출용 / 다이어리·RAG 답변용 모델 이름 |
| `AI_MONTHLY_TOKEN_BUDGET` | 이번 달(한국 시간) 실제 AI 토큰 합계 상한. 넘으면 AI 기능만 `429 ai_budget_exceeded`로 멈춘다. 사용량은 DB 표 `ai_usage_events`에 쌓인다 |
| `AI_PRICES` | 모델별 1M 토큰 가격(USD). 넣으면 로그와 `ai_usage_events`에 예상 비용이 기록된다 |

### 8.2 가짜 AI와 실제 AI

- 가짜 AI는 정해진 응답만 돌려준다. 화면·API 흐름 확인용이고 결과 품질과는 무관하다. 챗봇 프롬프트(`intent_classify`, `record_extract`)에는 키워드 규칙(`app/ai/fake_rules.py`)으로 답해서, 키 없이도 7.5절 시연이 된다.
- 실제 AI를 쓰다가 OpenAI가 느리거나 죽으면 정해진 횟수만 다시 시도하고 `503 ai_unavailable`로 끝난다. 연속 5번 실패하면 60초 동안 AI 호출을 쉬어서 다른 기능(로그인·반려동물 등)은 영향을 받지 않는다.
- 로그(`docker compose logs backend`)의 `"message": "ai call"` 줄에서 프롬프트·모델·토큰·지연 시간을 볼 수 있다. 사용자가 쓴 글은 로그에 남지 않는다.
- 외부로 보내기 전에 전화번호·이메일·주소·주민등록번호는 `[전화번호]`처럼 가려진다.

### 8.3 실제 연결 확인

```powershell
docker compose up --build -d backend
docker compose exec backend python -m app.ai.check
```

정상 출력 예:

```
[모델] fast: gpt-6-luna 사용 가능
[모델] main: gpt-6.2-sol 사용 가능
[호출] 성공: {'activity': 'walk', 'duration_minutes': 30, 'summary': '공원 산책 30분'}
[사용량] 입력 412 / 출력 31 토큰, 1830ms
```

- `확인 실패 (NotFoundError)`: 모델 이름이 틀렸거나 그 모델을 쓸 권한이 없다. OpenAI 대시보드의 모델 목록에서 이름을 확인해 `.env`의 `LLM_MODEL_FAST`/`LLM_MODEL_MAIN`을 고친다.
- `확인 실패 (AuthenticationError)`: 키가 틀렸다.
- `[호출] 실패: ai_budget_exceeded`: `AI_MONTHLY_TOKEN_BUDGET`을 늘린다.

### 8.4 평가 실행

평가 데이터는 `backend/app/ai/evals/datasets/*.yaml`. 사례마다 입력과 기대 결과가 있다.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.ai.evals                   # 오프라인 (가짜 응답, 비용 0)
python -m app.ai.evals --real            # 실제 AI로 채점 (토큰 비용 발생)
python -m app.ai.evals demo_extract.yaml --real
```

Docker: `docker compose exec backend python -m app.ai.evals --real`

출력 예: `demo_extract.yaml (demo_extract@v1): 5/5 passed`.

| 데이터셋 | 내용 | 사례 수 |
|---|---|---|
| `intent_classify.yaml` | 챗봇 의도 분류 (기록·문서·일정·다이어리·음식 질문/섭취·질병 질문·사진 검색·기타, 검색 중 이어 말) | 18 |
| `record_extract.yaml` | 기록 추출 (유형·날짜 표현·시간대·시각·태그·건강 진술) | 14 |
| `photo_search.yaml` | 사진 검색 조건 변경분 (기간 계산·단어·활동 유형·태그·이어 말: 추가·교체·빼기·처음부터). 여러 턴 사례는 사례별 `variables.current`로 앞 조건을 넣는다 | 13 |

- 기대값 키는 경로로 쓸 수 있다: `items.0.type`(목록 첫 항목), `items.#`(개수), `intents.has`(목록에 포함).
- 실제 AI 정확도는 `python -m app.ai.evals intent_classify.yaml record_extract.yaml photo_search.yaml --real`로 재고 PROGRESS.md 6단계 기록에 적는다.
- 오프라인 실행은 사례의 `fake_output`으로 채점하므로 항상 통과한다. 기대값과 형식이 맞는지 확인하는 용도다. 프롬프트를 바꾸면 새 버전 파일(`이름@v2.md`)을 만들고 평가를 다시 돌려 점수를 비교한다.

## 9. 파일 저장소

- 사진은 `STORAGE_BACKEND=local`이면 백엔드 컨테이너의 `/app/data/storage`에 저장된다. Docker 볼륨 `storage`라서 `docker compose down`으로는 지워지지 않고, `docker compose down -v`로 지운다 (DB 데이터도 함께 지워진다).
- 폴더 구조: `photos/{user_id}/`(사진첩 원본·썸네일), `diary/{user_id}/`(다이어리 사진 사본, 11단계), `temp/{user_id}/`(진단서 임시 파일, 9단계). 파일 이름은 난수라서 사용자가 올린 이름이 남지 않는다.
- 백엔드를 로컬에서 직접 실행하면 `backend/data/storage`에 저장된다 (`.env`의 `STORAGE_LOCAL_PATH`).
- 이미지는 폴더를 직접 열어 주지 않고 API로만 나간다: 로그인한 사용자가 받은 15분짜리 서명 주소(`/api/v1/files/...`)와, 공유 링크 화면(`/api/v1/public/shares/...`)뿐이다.
- 한도 바꾸기: `.env`의 `PHOTO_MAX_BYTES`(파일 크기), `PHOTO_MAX_SIDE_PX`(가로·세로), `PHOTOS_PER_UPLOAD`(한 번에 장수), `FILE_URL_TTL_SECONDS`, `SHARE_LINK_DEFAULT_DAYS`·`SHARE_LINK_MAX_DAYS`. 바꾼 뒤 `docker compose up -d backend`.
- 백업은 DB와 `storage` 볼륨을 함께 해야 한다 (13단계).
- S3로 바꾸기: `STORAGE_BACKEND=s3`는 아직 구현되지 않았다. `app/core/storage.py`의 `S3Storage`(put·open·delete·delete_prefix·exists)를 boto3로 채우고 기존 파일을 옮기는 스크립트가 필요하다 (D-10, S7-12).
- 정리: 사진을 지우면 파일도 함께 지운다. 서버가 도중에 꺼져서 생긴 주인 없는 파일을 찾아 지우는 작업은 아직 없다 (17단계 TODO).

## 10. RAG 지식 데이터 적재

챗봇의 음식·질병 답변은 `backend/knowledge_sample/*.md` 파일에서 나온다. 지금 들어 있는 16개는 **시연용 샘플**(직접 쓴 문장, 실제 검수 아님)이라 카드에 "시연용 샘플"이 표시된다.

**파일 모양** (맨 위 `---` 헤더 + 본문, 빈 줄로 문단 구분):

```
---
category: food            # food | disease
species: dog              # dog | cat | both
subject: 포도              # 질문에서 찾는 이름
aliases: [건포도, 레이즌]    # 같은 뜻의 다른 말
severity: danger          # 음식만: danger | caution | safe
title: 강아지에게 포도는 위험해요
source_org: 출처 기관 이름
source_url: https://...
license_note: 이용 허락 확인 내용
review_status: reviewed   # reviewed만 적재됨 (pending은 건너뜀)
reviewed_by: 검수자
reviewed_at: 2026-12-01
source_updated_on: 2026-11-01   # 카드에 "자료 기준일"로 표시
sample: true              # 샘플이면 true
---
본문...
```

출처·이용 허락·검수 항목이 하나라도 비면 그 파일은 **거부**된다.

**적재**: 컨테이너가 시작할 때 자동으로 한다. 직접 하려면 `docker compose exec api python -m app.knowledge.ingest` (폴더 지정 `--path`, 폴더에 없는 문서 삭제 `--prune`). 다시 실행해도 중복되지 않는다. OpenAI 키를 넣거나 바꾼 뒤에는 한 번 다시 적재해야 한다 (재시작하면 된다).

**확인**: 챗봇에 "포도 먹어도 돼?", "초콜릿 주워 먹었어", "켄넬코프 증상이 뭐야?"를 보내 본다.

## 11. 백그라운드 워커·메일 확인

### 11.1 로컬 메일함으로 확인

- 일정 당일 오전 6시(Asia/Seoul)에 인앱 알림을 만든다. 알림 화면에서 기본 시각을 바꿀 수 있다. API에서 일정별 `reminder_offset_minutes`를 지정한 경우에는 그 값이 우선한다.
- `notification-worker`는 1분마다 실행된다. 반복 일정을 90일 앞까지 보충하고, 알림 수신함을 만든다. 일정 삭제·건너뛰기, 주소 변경·수신 중지는 대기 중인 메일의 발송을 취소한다. 앱과 워커가 멈춰 있으면 작동하지 않는다.
- 주소를 등록하지 않거나 소유 확인을 하지 않아도 인앱 알림은 받는다. 기본 Mailpit은 실제 인터넷으로 메일을 보내지 않는다.
- PowerShell: `cd C:\Planning\test` 후 `docker compose up --build -d backend mailpit notification-worker frontend`. macOS/Linux: 프로젝트 폴더에서 같은 `docker compose up --build -d backend mailpit notification-worker frontend`를 실행한다.
- 화면에 로그인 → **내 계정 → 알림용 이메일**에 테스트 주소 등록 → 로컬 Mailpit `http://localhost:8025`에서 주소 확인 메일 열기 → 링크에서 **이메일 주소 확인하기**를 누른다. Mailpit에 표시된 메일은 Gmail로 전달되지 않는다. 프론트 주소가 3000이 아니면 메일 링크용 `FRONTEND_BASE_URL`도 맞춘다.
- 일정 알림은 당일 기본 시각이 지난 뒤 워커가 발견하면 생성한다. 워커가 날짜가 바뀔 때까지 멈춰 있던 지난 일정은 뒤늦게 재발송하지 않는다. 오전 6시보다 이른 일정도 기본값은 당일 오전 6시이므로 미리 받아야 하면 일정별 시각을 지정해야 한다.
- 알림 이메일에는 반려동물 이름과 일정·진료 내용을 넣지 않는다. 발송 실패 시 1·5·30분 뒤 재시도하고 네 번의 시도가 모두 실패하면 실패로 표시한다. SMTP가 메일을 수락한 직후 워커가 중단되면 발송 성공 기록 전에 재시도될 수 있다. 완전한 중복 방지는 발송 서비스의 멱등 기능이 필요하다.

### 11.2 실제 Gmail 수신 시험

현재 기본값은 Mailpit이므로 Gmail에는 도착하지 않는다. 실제 발신 계정을 마련한 뒤에만 아래를 설정한다. Gmail 주소 하나를 시험용 발신과 수신 양쪽에 쓸 수 있지만, 서비스 운영 발신자는 별도로 정한다. 로그인용 Google OAuth 권한과 메일 발송 권한은 별개다.

1. 발신용 Gmail에 2단계 인증을 켜고 Google의 [앱 비밀번호 안내](https://support.google.com/accounts/answer/185833)에 따라 앱 비밀번호를 만든다. Google은 앱 비밀번호 사용을 권장하지 않으며 일부 계정에서는 제공하지 않는다. 개인 계정보다 별도 시험용 발신 계정을 권한다.
2. 사용자가 직접 로컬 `.env`의 기존 같은 이름 값을 변경하거나 없는 항목만 추가한다. 다음은 **예시**이며, 실제 주소와 앱 비밀번호는 사용자만 입력하고 채팅이나 문서에 붙여 넣지 않는다.

```dotenv
MAIL_BACKEND=smtp
CRUMBIE_DOCKER_SMTP_HOST=smtp.gmail.com
CRUMBIE_DOCKER_SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_SSL=false
SMTP_USERNAME=<발신용-Gmail-주소>
SMTP_PASSWORD=<해당-계정의-앱-비밀번호>
MAIL_FROM=<발신용-Gmail-주소>
```

3. `docker compose up --build -d backend notification-worker frontend`로 재시작한다. 프로토타입 설정만 바꾸며 다른 프로젝트 컨테이너는 건드리지 않는다.
4. 앱 **내 계정 → 알림용 이메일**에 본인이 받을 Gmail을 입력한다. 확인 메일의 링크에서 확인을 완료한 뒤 일정 알림을 시험한다. 발신 계정과 수신 주소가 같아도 주소 확인은 필요하다. [Gmail SMTP 설정](https://support.google.com/mail/answer/7104828)
5. 다시 Mailpit을 쓰려면 발신 시험 설정을 되돌리고 백엔드와 워커를 재시작한다. 인증 없이 전송하는 Mailpit에서는 `SMTP_USERNAME`·`SMTP_PASSWORD`를 비우고 TLS 옵션도 끈다. 비밀번호 값은 로그나 오류 화면에 기록하지 않는다.

Supabase Auth의 메일 설정은 인증 메일에 관한 것이다. 여기의 일정 알림 워커가 Supabase Auth 설정만으로 자동 발송되는 것은 아니다. 서비스용 발신 제공자·도메인과 Supabase 사용 범위는 팀에서 결정한다.


## 12. 카카오·구글 로그인 설정
(15단계에서 작성)

## 13. 백업·복원
(17단계에서 작성)

## 14. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `docker compose up` 중 `Bind for 0.0.0.0:5432 failed: port is already allocated` | 로컬에 설치된 Postgres 등이 5432를 사용 중 | `netstat -ano \| findstr ":5432"`로 확인 → `.env`에서 `POSTGRES_PORT=15432`로 바꾸고 `docker compose up -d postgres` 다시 실행. 로컬 백엔드·테스트도 같은 값을 쓰므로 다른 설정은 바꿀 필요 없다 |
| `docker compose up` 중 `Bind for 0.0.0.0:8000 failed: port is already allocated` (3000도 같음) | 다른 컨테이너(예: 팀 저장소에서 띄운 백엔드)가 8000·3000을 사용 중 | `docker ps --format "table {{.Names}}\t{{.Ports}}"`로 확인 → 그 컨테이너를 멈추거나, `.env`에서 `BACKEND_PORT=8001`, `FRONTEND_PORT=3001`, `CORS_ORIGINS=http://localhost:3001`로 바꾸고 `docker compose up -d` 다시 실행. 확인 주소도 바꾼 포트로 연다 |
| 테스트·백엔드가 `password authentication failed for user "crumbie"` | ① 5432에 다른 Postgres가 떠 있어 그쪽에 접속함 ② DB를 처음 띄운 뒤 `POSTGRES_PASSWORD`를 바꿈 | ① 위 행처럼 포트 변경 ② 비밀번호를 원래대로 돌리거나, 데이터를 지워도 되면 `docker compose down -v` 후 다시 `up` |
| `error during connect ... dockerDesktopLinuxEngine` 또는 `Cannot connect to the Docker daemon` | Docker Desktop이 실행 중이 아님 | Docker Desktop 실행 → 왼쪽 아래 "Engine running" 확인 → `docker info` |
| Docker Desktop이 "WSL 2 installation is incomplete" | WSL 2 미설치·구버전 | 관리자 PowerShell에서 `wsl --install` 또는 `wsl --update` → 재부팅 |
| `Activate.ps1 ... 이 시스템에서 스크립트를 실행할 수 없으므로` | PowerShell 실행 정책 | `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` (한 번만). 지금 창에만 허용하려면 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |
| `py -3.12`: `No suitable Python runtime found` | Python 3.12 미설치 | 1.2절로 설치. 설치된 버전 목록은 `py -0` |
| 컨테이너에서 `/bin/sh^M: bad interpreter` 또는 `exec format error` | 셸 스크립트·설정 파일이 CRLF 줄바꿈 | 저장소의 `.gitattributes`가 `*.sh`, `*.py`, `*.yml`, `Dockerfile`을 LF로 고정한다. `git config --global core.autocrlf false` 후 `git add --renormalize .` → 커밋. 편집기에서 해당 파일 줄바꿈을 LF로 저장 |
| `git status`에 손대지 않은 파일이 전부 수정됨으로 나옴 | 줄바꿈 설정 차이 | 위 행과 같이 `core.autocrlf false` + `git add --renormalize .` |
| pytest가 `Postgres에 연결할 수 없어요` | DB가 안 떠 있음, 포트 불일치 | `docker compose ps`로 postgres가 `healthy`인지 확인, `.env`의 `POSTGRES_HOST=localhost`, `POSTGRES_PORT` 확인 |
| `alembic` 명령이 `Can't locate revision identified by '0002'` | DB에는 적용됐는데 그 마이그레이션 파일이 없음 (파일 삭제·다른 폴더) | 파일을 되살리거나, 로컬이면 `python -m app.scripts.reset_db --yes` |
| `Multiple head revisions are present` | 마이그레이션 번호 충돌 | 5.5절 |
| `permission denied to create extension "vector"` | Docker가 아닌 다른 Postgres에 접속 중이고, 그 계정이 슈퍼유저가 아님 | `.env`의 포트가 Docker Postgres를 가리키는지 확인 (14절 첫 행) |
| `docker compose logs backend`에 마이그레이션 오류 후 컨테이너 재시작 반복 | 컨테이너 시작 시 `alembic upgrade head` 실패 | 로그의 오류를 보고 로컬에서 `alembic upgrade head`로 재현. 로컬 DB만 꼬였으면 `reset_db` |
| API가 `401 unauthorized` 또는 `token_expired` | 토큰 없음, 15분 만료, 로그아웃·비밀번호 변경으로 세션 종료 | 다시 로그인해서 새 토큰으로 Authorize (7.1절) |
| POST·PUT·DELETE가 `403 csrf_failed` | 쿠키로 인증됐는데 `X-CSRF-Token` 헤더가 없음 (Swagger에서 Authorize 안 함) | Swagger: Authorize로 Bearer 토큰 넣기. 프론트: `csrf_token` 쿠키 값을 헤더로 보내기 |
| 프론트 화면에서 계속 로그인 화면으로 돌아옴 / 모든 요청이 실패 | 프론트가 백엔드 주소를 못 찾음 (컨테이너 밖에서 `npm run dev`를 쓰는데 `BACKEND_INTERNAL_URL`이 없음) | 7.8절의 `BACKEND_INTERNAL_URL` 설정 후 다시 실행. 컨테이너를 쓸 때는 `docker compose ps`로 backend가 healthy인지 확인 |
| 공유 링크를 열면 주소가 `localhost:3000`이라 열리지 않음 | `FRONTEND_BASE_URL`이 실제 프론트 포트와 다름 | `.env`의 `FRONTEND_BASE_URL`을 바꾸고 backend 재시작. 이미 만든 링크는 다시 만든다 |
| 로그인이 `429 login_locked` | 같은 이메일로 비밀번호를 5번 이상 틀림 | 10분 기다리면 풀린다. 로컬에서 바로 풀려면 `reset_db` |
| 알림 이메일 등록이 `503 mail_unavailable` | Mailpit(또는 SMTP 서버)이 꺼져 있음 | `docker compose up -d mailpit`, `.env`의 `SMTP_HOST`·`SMTP_PORT` 확인 |
| AI 기능이 `503 ai_unavailable` | OpenAI 지연·장애, 또는 연속 실패로 60초 휴식 중 | 잠시 후 다시. 계속되면 `docker compose logs backend`에서 `ai call failed` 확인 |
| AI 기능이 `503 ai_misconfigured` | 키 오류, 모델 이름 오류 | 8.3절 `python -m app.ai.check` |
| 챗봇 메시지가 `400 idempotency_key_required` / `idempotency_key_invalid` | `Idempotency-Key` 헤더가 없거나 형식이 틀림 | 영문·숫자·`-`·`_` 8~100자. UUID를 쓰면 된다 (7.5절) |
| 챗봇 메시지가 `409 idempotency_key_reused` | 같은 키로 다른 내용을 보냄 | 새 요청에는 새 키. 재시도할 때만 같은 키 |
| 챗봇 메시지가 `409 request_in_progress` | 같은 키 요청이 아직 처리 중 | 잠시 후 같은 키로 다시. 5분 넘게 걸려 있던 키는 자동으로 풀린다 |
| 사진 올리기가 `415 unsupported_file_type` | 이미지가 아니거나 JPEG·PNG·WebP가 아님 (HEIC·GIF 불가) | 사진을 JPEG로 저장해서 다시 올린다 |
| 사진 올리기가 `413 file_too_large` 또는 `422 image_too_large` | 10MB 초과, 가로·세로 8000px 초과 | 크기를 줄여서 올린다. 한도는 9절 |
| 사진 올리기가 `422 invalid_image` | 파일이 깨졌거나 끝까지 못 읽음 | 다른 파일로 다시 |
| 사진 검색이 "찾는 사진이 없어요"만 나옴 | 코멘트·태그·활동 설명에 그 말이 글자 그대로 없음 ("바다"는 "바닷가"를 못 찾음), 기간이 틀림 | 카드 `fields.conditions`에서 해석된 조건을 확인하고 말을 바꿔 다시. 사진을 올릴 때 코멘트·태그를 적어 두면 잘 찾힌다 |
| `docker compose up` 뒤에도 `/conversations`에 PATCH·DELETE가 없음 | 이미지가 옛 코드 | `docker compose up --build -d` |
| 이미지 주소를 열면 `404 not_found` | 서명 주소가 15분이 지나 만료됨, 사진 삭제됨 | 사진 목록·상세를 다시 불러 새 `url`을 받는다 |
| 사진 올리기 중 `500`, 로그에 `Permission denied` ... `storage` | 저장 폴더에 쓸 권한 없음 (예전에 만든 볼륨이 root 소유) | `docker compose down` 후 `docker volume rm <프로젝트>_storage` 하고 `docker compose up --build -d` |
| 사진 날짜 변경이 `409 confirm_activity_date_change` | 연결된 활동이 있어서 활동일도 바꿀지 물어보는 것 | 본문에 `"update_linked_activity": true` 또는 `false`를 같이 보낸다 |
| 채팅이 `404 photo_not_found` | `photo_ids`가 없거나 다른 사용자·다른 반려동물의 사진 | 먼저 `POST /pets/{pet_id}/photos`로 올린 id를 쓴다 |
| `POST /conversations`가 `409 pet_required` | 반려동물 미등록 | 7.3절로 먼저 등록 |
| `/actions`가 `409 no_pending_question` 또는 `400 unknown_action` | 답할 질문이 없거나, 질문 카드에 없는 `action_id` | `GET /api/v1/conversations/{id}`의 `pending_question.actions[].id`만 보낸다 |
| AI 기능이 `429 ai_budget_exceeded` | 이번 달 토큰 상한 도달 | `.env`의 `AI_MONTHLY_TOKEN_BUDGET` 확인 |
| `uvicorn` 실행 시 `[Errno 10048] ... 8000` | 8000 포트 사용 중 (백엔드 컨테이너 등) | `docker compose stop backend` 또는 `uvicorn app.main:app --reload --port 8001` |
| http://localhost:8000/health/ready 가 503 `{"status":"unavailable"...}` | 백엔드는 살아 있지만 DB에 접속 못 함 | postgres 컨테이너 상태와 `.env` 값 확인. `/health`는 200이어야 정상 (DB와 무관) |
| Mailpit 화면이 안 열림 | 컨테이너 미실행, 포트 변경 | `docker compose ps mailpit`, `.env`의 `MAILPIT_UI_PORT` 확인 |


## 다이어리 시연 (11단계)

1. 실제 활동·건강 기록 또는 사진을 저장한다. 챗봇에 `지난주 산책 일지 만들어줘`라고 말하거나 다이어리 화면에서 기간·주제를 선택한다. 사진이 없으면 글로만 만들 수 있다.
2. 기록이 50건을 넘으면 범위를 확인한 뒤 다시 생성한다. 초안은 백그라운드 워커가 처리한다. 생성 중 또는 미완성 초안은 다이어리 화면의 별도 영역에서 다시 열거나 지울 수 있다.
3. 제목·내용과 사진을 검토하고 저장한다. 사진은 최대 2장이다. 자동 추천 외 사진을 고르려면 기존 선택을 해제한 뒤 같은 기간의 다른 사진을 선택한다. 사진은 다이어리 전용 사본이며 원본을 지워도 유지된다. 저장 후 목록·수정·삭제·PDF 내보내기와 선택 공유를 사용할 수 있다.
4. 공유 주소는 생성 직후 복사한다. 기존 활성 공유는 상세 화면에서 해제하며, 다이어리 삭제 시에도 무효화된다. 기기의 공유 메뉴를 지원하면 카카오톡을 선택할 수 있고, 그렇지 않으면 링크를 복사해 붙여 넣는다. 전용 카카오 공유 SDK는 아직 연동하지 않았다.

`diary-worker`가 실행 중이어야 초안 생성이 진행된다. 상태는 `docker compose ps diary-worker`, 오류는 `docker compose logs diary-worker`에서 확인한다. AI 설정이 없는 오프라인 모드에서는 기록을 그대로 간단히 보여 주며 실제 모델을 평가한 결과는 아니다.


## 음성 입력 시연 (14단계)

1. OpenAI 음성 전사를 사용할 수 있는 기존 API 키를 준비한다. `.env.example`의 `STT_PROVIDER=auto`, `STT_MODEL=gpt-transcribe`는 기본값이며, `auto`는 기존 OpenAI 사용 설정을 따른다. 키가 없으면 음성 변환 대신 글 입력을 안내한다.
2. 프로토타입 챗봇에서 마이크 버튼을 누르고 녹음 시작을 선택한다. 브라우저 권한을 허용하고 60초 이내에 말한 뒤 **녹음 마치고 변환**을 누른다. 60초에 도달하면 자동으로 변환을 시작한다.
3. 결과를 확인·수정하고 **입력창에 넣기**를 누른 다음, 챗봇의 **보내기**를 눌러야 기록이 처리된다. 취소하거나 권한을 거부해도 글로 입력할 수 있다.
4. 브라우저 `localhost` 또는 HTTPS에서 마이크 권한을 허용해야 한다. 서버는 16비트 단일 채널 PCM WAV, 최대 60초·10MB를 허용한다. 오디오 파일은 클라이언트와 서버에서 파일로 보관하지 않는다.

전사 요청에는 OpenAI API 사용료가 발생한다. 2026-12-18 [공식 요금표](https://developers.openai.com/api/docs/pricing)의 `gpt-transcribe` 추정액은 분당 $0.0045다. 전사 오디오 전송과 보관 조건은 [데이터 제어 문서](https://developers.openai.com/api/docs/guides/your-data)를 확인한다. 기존 LLM 토큰 한도는 음성 전사 비용을 제한하지 않는다. 처리 완료 응답을 받지 못한 경우 음성·전사문을 저장하지 않으므로 다시 녹음해야 한다.
