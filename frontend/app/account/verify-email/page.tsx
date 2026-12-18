"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useMockState } from "../../_components/MockState";
import { ApiError, post } from "../../_lib/api";
import type { NotificationEmailStatus } from "../../_lib/types";

export default function VerifyNotificationEmailPage() {
  const { auth, refreshAccount } = useMockState();
  const initialized = useRef(false);
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    setToken(new URL(window.location.href).searchParams.get("token"));
    window.history.replaceState(null, "", window.location.pathname);
    setReady(true);
  }, []);

  const verify = async () => {
    if (!token || busy) return;
    setBusy(true);
    setError("");
    try {
      await post<NotificationEmailStatus>("/me/notification-email/verify", { token });
      if (auth === "in") await refreshAccount().catch(() => undefined);
      setToken(null);
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "주소를 확인하지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="content">
      <section className="card card-lg stack" style={{ maxWidth: 600, margin: "var(--space-8) auto" }}>
        <h1>알림용 이메일 확인</h1>
        {done ? <p role="status">이메일 주소를 확인했어요. 등록된 일정 알림을 이메일로 받을 수 있어요.</p> :
          <p>직접 요청한 메일이라면 아래 버튼을 눌러 주소 확인을 완료해 주세요.</p>}
        {ready && !token && !done && <p className="help is-error" role="alert">확인 링크가 없거나 이미 사용했어요. 내 계정에서 확인 메일을 다시 요청해 주세요.</p>}
        {error && <p className="help is-error" role="alert">{error}</p>}
        {!done && token && <div><button className="btn btn-primary" type="button" disabled={busy} onClick={() => void verify()}>이메일 주소 확인하기</button></div>}
        <Link className="link" href="/account">내 계정으로 이동</Link>
      </section>
    </main>
  );
}
