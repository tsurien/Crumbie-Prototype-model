# 팀헬퍼 최종 프로젝트

## 프로젝트 개요
* ...

## 팀원 소개

| 이름 | 역할 |
| --- | --- |
| 이홍진 | 팀장 · PM, 백엔드 설계, 프론트엔드 설계/개발, CI/CD |
| 성관현 | 팀원 · 백엔드 개발 |
| 조권식 | 팀원 · 기획 총괄, 문서화, 발표, QA |
| 신영석 | 팀원 · 에이전트, RAG, 프롬프트 |

## 프로젝트 구조

```
backend/    FastAPI (Python 3.12)  - GET /, GET /health
frontend/   Next.js (Node 22)      - /, /api/health
docker-compose.yml                 - 로컬 통합 실행
.github/workflows/ci.yml           - CI (테스트 · 빌드 · Docker 스모크 테스트)
```

## 로컬 실행

사전 준비: Docker Desktop (도커 없이 실행 시 Python 3.12+, Node.js 22+)

### 1. Docker로 전체 실행 (권장)

```bash
docker compose up --build -d   # 빌드 후 백그라운드 실행
docker compose ps              # STATUS가 (healthy)인지 확인
docker compose logs -f         # 로그 보기
docker compose down            # 종료
```

- Backend: http://localhost:8000 (API 문서: http://localhost:8000/docs, 헬스체크: `/health`)
- Frontend: http://localhost:3000 (헬스체크: `/api/health`)

### 2. 도커 없이 개별 실행 (개발용)

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload   # http://localhost:8000

# Frontend (새 터미널)
cd frontend
npm ci
npm run dev                     # http://localhost:3000
```

### 3. CI와 동일한 검사 직접 돌려보기

```bash
cd backend && pytest -q          # 백엔드 테스트 (venv 활성화 상태)
cd frontend && npm run build     # 프론트엔드 빌드
```

## CI (GitHub Actions)

`main`, `dev` 브랜치에 push 또는 PR 시 실행됩니다. 단, `docs/` 폴더 파일이나 `.md` 파일만 변경된 경우에는 실행되지 않습니다.

1. **backend** – `pytest`
2. **frontend** – `npm ci && npm run build`
3. **docker** – 두 이미지 빌드 → `docker compose up --wait` (HEALTHCHECK 통과 대기) → `curl` 스모크 테스트

CD(AWS 배포)는 추후 추가 예정입니다.
