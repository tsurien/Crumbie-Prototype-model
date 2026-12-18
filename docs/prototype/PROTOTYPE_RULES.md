# Prototype rules (override for this folder)

This folder (`C:\Planning\test`) is an **independent Crumbie prototype**. The team repository is a read-only source for the latest planning and design documents; its coding workflow does not apply here.

## Prototype rules
- The developer may add dependencies, edit `docker-compose.yml`, `.env.example`, `requirements*.txt`, migrations and Dockerfiles. Pin every Python package with `==` to the latest stable version at install time, and record why it was added in `docs/prototype/DECISIONS.md`.
- Do not touch `frontend/` unless the step explicitly says so.
- Never read or print `.env`. Add new keys to `.env.example` with a placeholder value and a one-line comment.

## Keep the code portable to the team repo
- Keep the team folder layout: `app/core/`, `app/<domain>/{router,schemas,service,models}.py`, `tests/test_<domain>.py`.
- Routes: `APIRouter(prefix="/api/v1/<plural>")`, snake_case JSON, ISO 8601 dates, Pydantic request and response models on every endpoint.
- One Alembic migration per step (per domain), so steps can be ported to the team repo in order.
- All AI code lives in `app/ai/` behind interfaces. Domain services never call an LLM SDK directly.

## Every step must end with (Definition of Done)
1. Run only tests that cover the changed behavior. Do not run the full suite unless the user requests it; report when the targeted runner is unavailable or a check fails.
2. `docker compose up --build -d` works and `GET /health/ready` returns ok.
3. `docs/SETUP.md` updated so a new teammate on Windows can reproduce the environment from zero (exact commands, expected output, common errors).
4. `docs/prototype/DECISIONS.md` updated with every choice made (what, why, alternatives, how to revert).
5. `docs/prototype/PROGRESS.md` updated: step status, requirement IDs covered, known gaps, TODOs left for later steps.
6. `docs/api/openapi.json` re-exported from the running app.

## Working style
- Before writing code for a step, show a short plan (files to change, data impact, open questions); proceed once the user has authorized the work.
- If the planning doc (`docs/planning/크럼비_팀헬퍼_프로젝트기획서_요구사항포함.md`) is ambiguous, list the question and propose a default; do not invent features outside it.
- Reply to me in Korean. Code and comments in English; docs in Korean.
- Windows first: give PowerShell commands, then macOS/Linux equivalents.
