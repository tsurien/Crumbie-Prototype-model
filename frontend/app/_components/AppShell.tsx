"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "./Icon";
import { useMockState } from "./MockState";
import { EmptyState, Mascot } from "./ui";

/** 사이드바 메뉴 (기획서 5.1). 알림·내 계정은 상단 우측 아이콘에서만 들어간다. */
const mainNav = [
  { href: "/", label: "홈", icon: "home" },
  { href: "/chat", label: "AI 챗봇", icon: "chat" },
  { href: "/photos", label: "사진첩", icon: "image" },
  { href: "/diary", label: "다이어리", icon: "book" },
  { href: "/health", label: "건강관리", icon: "heart" },
  { href: "/calendar", label: "캘린더", icon: "calendar" },
  { href: "/stats", label: "통계", icon: "chart" },
];

const tabNav = [
  { href: "/", label: "홈", icon: "home" },
  { href: "/photos", label: "사진첩", icon: "image" },
  { href: "/chat", label: "챗봇", icon: "chat", center: true },
  { href: "/calendar", label: "캘린더", icon: "calendar" },
];

/** 아직 백엔드에 연결하지 않은 화면. 해당 단계가 끝나면 목록에서 뺀다. */
const mockPaths: string[] = [];

/** 반려동물이 없어도 열 수 있는 화면 */
const petFreePaths = ["/notifications", "/account"];

function isActive(path: string, href: string) {
  if (href === "/") return path === href;
  return path === href || path.startsWith(href + "/");
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { auth, pet, everRegistered, unreadCount, logout } = useMockState();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [collapsed, setCollapsed] = useState(false);
  const [peek, setPeek] = useState(false);

  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    if (auth === "out") router.replace("/login");
  }, [auth, router]);
  useEffect(() => {
    if (theme) document.documentElement.dataset.theme = theme;
  }, [theme]);

  const toggleTheme = () => setTheme((current) => (current === "dark" ? "light" : "dark"));

  const unread = unreadCount;
  const isChat = isActive(path, "/chat");
  const isRail = isChat && collapsed; // 접이식 사이드바는 챗봇에서만 (FR-021)
  const needsPet = !petFreePaths.some((p) => isActive(path, p));

  const isMock = mockPaths.some((p) => (p === "/" ? path === "/" : isActive(path, p)));

  if (auth !== "in") {
    return (
      <div className="content" role="status" aria-live="polite">
        <p className="muted small">불러오는 중이에요…</p>
      </div>
    );
  }

  const renderSidebar = (collapsible: boolean) => (
    <nav className="sidebar" aria-label="주요 메뉴">
      <Link href="/" className="brand">
        <Mascot size={34} />
        <span className="nav-label">크럼비</span>
      </Link>
      <ul className="nav-list">
        {collapsible && (
          <li>
            <button
              type="button"
              className="nav-item"
              aria-expanded={!collapsed}
              onClick={() => {
                setCollapsed((v) => !v);
                setPeek(false);
              }}
            >
              <Icon name="menu" />
              <span className="nav-label">{collapsed ? "메뉴 펼치기" : "메뉴 접기"}</span>
            </button>
          </li>
        )}
        {mainNav.map((n) => (
          <li key={n.href}>
            <Link
              href={n.href}
              className={`nav-item${isActive(path, n.href) ? " is-active" : ""}`}
              aria-current={isActive(path, n.href) ? "page" : undefined}
            >
              <Icon name={n.icon} />
              <span className="nav-label">{n.label}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="sidebar-foot">
        <button className="nav-item" onClick={toggleTheme} type="button">
          <Icon name="sparkle" />
          <span className="nav-label">라이트/다크 전환</span>
        </button>
        <button type="button" className="nav-item" onClick={() => void logout()}>
          <Icon name="logout" />
          <span className="nav-label">로그아웃</span>
        </button>
      </div>
    </nav>
  );

  return (
    <div className={`shell${isRail ? " is-rail" : ""}${pet && pet.status !== "living" ? " is-memorial-mode" : ""}`}>
      {/* 접은 상태에서 마우스를 올리거나 키보드로 들어오면 메뉴명을 잠시 보여준다 */}
      <aside
        className={`shell-side${isRail && peek ? " is-peek" : ""}`}
        onMouseEnter={() => setPeek(true)}
        onMouseLeave={() => setPeek(false)}
        onFocus={(e) => e.target.matches(":focus-visible") && setPeek(true)}
        onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setPeek(false)}
      >
        {renderSidebar(isChat)}
      </aside>

      <div className={`drawer${open ? " is-open" : ""}`} inert={!open}>
        <div className="drawer-scrim" onClick={() => setOpen(false)} />
        <div className="drawer-panel">
          <button className="icon-btn drawer-close" onClick={() => setOpen(false)} aria-label="메뉴 닫기" type="button">
            <Icon name="x" />
          </button>
          {renderSidebar(false)}
        </div>
      </div>

      <div className="shell-main">
        <header className="topbar">
          <Link href="/" className="brand">
            <Mascot size={28} />
            <span>크럼비</span>
          </Link>
          <span className="mockup-badge">UI 목업</span>
          {/* 첫 번째 알림, 두 번째 프로필 (FR-064, FR-003) */}
          <div className="topbar-actions">
            <Link
              href="/notifications"
              className="icon-btn"
              aria-label={unread ? `받은 알림, 읽지 않은 알림 ${unread}개` : "받은 알림"}
              title="받은 알림"
            >
              <Icon name="bell" size={22} />
              {unread > 0 && (
                <span className="topbar-count num" aria-hidden="true">
                  {unread}
                </span>
              )}
            </Link>
            <Link href="/account" className="icon-btn" aria-label="내 계정" title="내 계정">
              <span className="profile-avatar">
                <Icon name="user" size={20} />
              </span>
            </Link>
          </div>
        </header>
        <main className="content">
          {isMock && pet && (
            <div className="notice" role="note" style={{ marginBottom: "var(--space-4)" }}>
              <Icon name="info" />
              <span>이 화면은 아직 백엔드와 연결되지 않은 목업이에요. 보이는 기록은 예시 데이터예요.</span>
            </div>
          )}
          {!needsPet || pet ? (
            children
          ) : everRegistered ? (
            <EmptyState
              title="반려동물 기록이 삭제됐어요"
              desc="이 계정에서는 반려동물을 다시 등록할 수 없어요. 다른 아이를 기록하려면 새 계정이 필요해요."
            />
          ) : (
            <EmptyState
              title="먼저 반려동물을 등록해 주세요"
              desc="이름·종류·나이만 알려주시면 바로 기록을 시작할 수 있어요."
              action={
                <Link href="/account/pets" className="btn btn-primary">
                  반려동물 등록하기
                </Link>
              }
            />
          )}
        </main>
      </div>

      <nav className="tabbar" aria-label="하단 메뉴">
        {tabNav.map((t) => (
          <Link
            key={t.href}
            href={t.href}
            className={`tab${t.center ? " is-center" : ""}${isActive(path, t.href) ? " is-active" : ""}`}
          >
            <span className="tab-icon">
              <Icon name={t.icon} size={t.center ? 24 : 22} />
            </span>
            <span>{t.label}</span>
          </Link>
        ))}
        <button className="tab" onClick={() => setOpen(true)} type="button">
          <span className="tab-icon">
            <Icon name="menu" size={22} />
          </span>
          <span>전체 메뉴</span>
        </button>
      </nav>
    </div>
  );
}
