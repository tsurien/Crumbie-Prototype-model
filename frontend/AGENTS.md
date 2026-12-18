<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->

<!-- 위 BEGIN/END 마커 블록은 `next dev`가 자동으로 관리한다. 수정하지 말고, 팀 규칙은 아래에만 쓴다. -->

# frontend 지침 (Next.js)

루트 `AGENTS.md`의 공통 규칙을 먼저 따르고, 아래는 `frontend/` 작업에만 적용한다.

## 실행·검사

```bash
cd frontend
npm ci
npm run dev      # http://localhost:3000
npm run build    # 작업 완료 전 반드시 통과 (CI와 동일)
```

- `npm install <패키지>`로 의존성을 추가하지 않는다. `package.json`, `package-lock.json`은 공용 파일이다. 필요하면 이유와 함께 제안만 한다.
- Next.js 16은 학습 데이터와 API가 다를 수 있다. 라우팅, 데이터 패칭, 캐싱 코드를 쓰기 전에 위 블록의 안내대로 `node_modules/next/dist/docs/`를 확인한다.

## 폴더 구조 (App Router)

```
app/
  layout.tsx            # 루트 레이아웃 (공용)
  login/                # 로그인
  (app)/                # 로그인 후 화면 그룹, AppShell 적용
    layout.tsx          # (공용)
    page.tsx            # 홈
    <feature>/page.tsx  # diary, photos, health, calendar, chat, stats, settings ...
  _components/          # 여러 화면이 함께 쓰는 공용 컴포넌트 (공용)
  _mock/data.ts         # 목업 데이터, 타입 (API 연동 전까지 사용)
  api/                  # Next.js route handler (헬스체크 등)
themes/crumbie-pet-theme/   # 디자인 테마 (공용)
```

- 화면은 자기 담당 `app/(app)/<feature>/` 폴더 안에서만 만든다.
- 그 화면에서만 쓰는 컴포넌트는 `app/(app)/<feature>/_components/`에 둔다. 공용 `app/_components/`에 넣지 않는다.
- `app/_components/`의 기존 컴포넌트(`PageHeader`, `Polaroid`, `PetAvatar`, `EmptyState` 등)를 먼저 찾아서 재사용한다. 비슷한 컴포넌트를 새로 만들지 않는다.
- 공용 컴포넌트에 기능을 추가해야 하면 기존 props를 깨지 않는 방향으로, 별도 PR로 올린다.

## 디자인

- 화면이나 스타일을 만들기 전에 `themes/crumbie-pet-theme/SKILL.md`를 읽고 따른다.
- 색, 간격, 반경, 그림자, 글꼴은 `themes/crumbie-pet-theme/tokens.css`의 CSS 변수만 쓴다. 헥스 코드를 직접 적지 않는다.
- 새 전역 CSS 파일을 추가하지 않는다. 화면 전용 스타일은 CSS Module(`*.module.css`)로 해당 폴더에 둔다.

## 코드 규칙

- TypeScript strict. `any`를 쓰지 않는다.
- 기본은 Server Component. 상태, 이벤트, 브라우저 API가 필요할 때만 파일 맨 위에 `"use client"`를 붙인다.
- API 응답 타입은 백엔드 OpenAPI 스키마와 일치시킨다. JSON 필드는 `snake_case`를 그대로 쓰고, 프론트에서 임의로 형태를 바꾼 타입을 만들지 않는다.
- 백엔드 호출 주소는 환경변수로 받는다. URL을 하드코딩하지 않는다.
- API가 준비되기 전에는 `app/_mock/data.ts`를 쓴다. 새 목업 데이터가 필요하면 자기 기능 이름으로 구분해서 추가하고, 다른 기능의 목업은 수정하지 않는다.
- 로그인하지 않은 사용자에게 회원 전용 화면을 보여주지 않는다. 다만 실제 접근 검사는 백엔드가 한다 (NFR-001, NFR-004). 가족 권한에 따른 화면 구분은 P2이므로 만들지 않는다.
- 사용자에게 보이는 문구는 한국어로 쓴다.
