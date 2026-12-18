"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Icon } from "../../_components/Icon";
import { useMockState } from "../../_components/MockState";
import { PageHeader } from "../../_components/ui";
import { ApiError, get, post, put } from "../../_lib/api";
import type { NotificationOut, NotificationSettings, Page } from "../../_lib/types";

const statusText: Record<NotificationOut["email_status"], string> = {
  none: "인앱 알림", pending: "이메일 발송 대기", sent: "이메일 발송됨",
  failed: "이메일 발송 실패", cancelled: "이메일 발송 취소",
};

const formatTime = (value: string) => new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit",
}).format(new Date(value));

export default function NotificationsPage() {
  const router = useRouter();
  const { notificationEmail, notificationEmailVerified, unreadCount, refreshUnread } = useMockState();
  const [items, setItems] = useState<NotificationOut[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [settings, setSettings] = useState<NotificationSettings | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [page, preferences] = await Promise.all([
        get<Page<NotificationOut>>("/notifications", { limit: 20 }),
        get<NotificationSettings>("/notification-settings"),
      ]);
      setItems(page.items);
      setCursor(page.next_cursor);
      setSettings(preferences);
      setError("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "알림을 불러오지 못했어요.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const more = async () => {
    if (!cursor) return;
    setBusy(true);
    try {
      const page = await get<Page<NotificationOut>>("/notifications", { limit: 20, cursor });
      setItems((old) => [...old, ...page.items]);
      setCursor(page.next_cursor);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "알림을 더 불러오지 못했어요.");
    } finally { setBusy(false); }
  };

  const open = async (item: NotificationOut) => {
    try {
      if (!item.read_at) await post<NotificationOut>(`/notifications/${item.id}/read`);
      await refreshUnread();
      const target = item.target;
      router.push(target.type === "occurrence" && target.date
        ? `/calendar?date=${encodeURIComponent(target.date)}&item=${encodeURIComponent(target.id)}` : "/chat");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "알림을 열지 못했어요.");
    }
  };

  const readAll = async () => {
    try {
      await post("/notifications/read-all");
      await Promise.all([load(), refreshUnread()]);
    } catch (err) { setError(err instanceof ApiError ? err.message : "읽음 처리하지 못했어요."); }
  };

  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!settings) return;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      setSettings(await put<NotificationSettings>("/notification-settings", { ...settings, default_reminder: "06:00" }));
      setMessage("알림 설정을 저장했어요.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "설정을 저장하지 못했어요.");
    } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="받은 알림" desc="일정 알림은 일정 당일 오전 6시(한국 시간)에 보내요." />
      <div className="stack-lg" style={{ maxWidth: 720 }}>
        {error && <div className="notice" role="alert">{error} <button className="btn btn-ghost btn-sm" type="button" onClick={() => void load()}>다시 시도</button></div>}
        <section className="card card-lg">
          <div className="card-head"><h2>알림 목록</h2>{unreadCount > 0 && <button className="btn btn-ghost btn-sm" type="button" onClick={() => void readAll()}>모두 읽음</button>}</div>
          {loading ? <p className="muted small">알림을 불러오고 있어요.</p> : items.length === 0 && !error ? <p className="muted small">받은 알림이 없어요. 챗봇으로 일정을 등록하면 알려드려요.</p> : null}
          <ul className="list">
            {items.map((item) => (
              <li key={item.id}>
                <button type="button" className="list-row" style={{ width: "100%", textAlign: "left", alignItems: "flex-start" }} onClick={() => void open(item)}>
                  <span className="date-box" style={{ background: item.read_at ? "var(--color-surface-muted)" : "var(--color-primary-soft)", color: "var(--color-primary)" }}><Icon name="bell" size={20} /></span>
                  <span className="grow stack" style={{ gap: "var(--space-1)" }}>
                    <strong>{item.title}</strong><span className="small">{item.body}</span>
                    <span className="row"><span className={`badge${item.read_at ? "" : " badge-info"}`}>{item.read_at ? "확인함" : "새 알림"}</span><span className="badge">{statusText[item.email_status]}</span><span className="muted tiny num">{formatTime(item.notify_at)}</span></span>
                  </span>
                  <Icon name="right" size={16} className="muted" />
                </button>
              </li>
            ))}
          </ul>
          {cursor && <button className="btn btn-ghost" type="button" disabled={busy} onClick={() => void more()}>이전 알림 더 보기</button>}
        </section>
        {settings && <form className="card card-lg stack" onSubmit={save}>
          <h2>알림 받는 방법</h2>
          <div className="row between card" style={{ background: "var(--color-surface-muted)" }}>
            <div><div className="muted small">일정 알림 시각</div><strong>오전 6시 고정</strong></div>
            <span className="badge">당일 · 한국 시간</span>
          </div>
          <label className="row small"><input type="checkbox" checked={settings.email_enabled} onChange={(event) => setSettings({ ...settings, email_enabled: event.target.checked })} /> 이메일로도 받기</label>
          <p className="help">{notificationEmail && notificationEmailVerified ? `확인된 주소 ${notificationEmail}로 보내요.` : "확인된 수신 주소가 없어 인앱 알림만 제공해요."} <Link href="/account" className="link">내 계정에서 주소 관리</Link></p>
          <p className="help">이메일에는 일정, 진료, 반려동물의 상세 정보를 넣지 않아요.</p>
          {message && <p role="status" className="help">{message}</p>}
          <div><button className="btn btn-primary" type="submit" disabled={busy}>알림 설정 저장</button></div>
        </form>}
      </div>
    </>
  );
}
