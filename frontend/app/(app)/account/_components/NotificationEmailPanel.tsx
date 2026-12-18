"use client";

import { useState } from "react";
import { ApiError, del, put } from "../../../_lib/api";
import type { NotificationEmailStatus } from "../../../_lib/types";
import { useMockState } from "../../../_components/MockState";

export function NotificationEmailPanel() {
  const { notificationEmail, notificationEmailVerified, refreshAccount } = useMockState();
  const [address, setAddress] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const register = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await put<NotificationEmailStatus>("/me/notification-email", { email: address.trim() });
      await refreshAccount();
      setAddress("");
      setMessage("확인 메일을 보냈어요. 메일의 링크를 열어 주소 확인을 마쳐 주세요.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "확인 메일을 보내지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await del("/me/notification-email");
      await refreshAccount();
      setMessage("이메일 알림을 중지했어요. 앱 안의 알림은 계속 받을 수 있어요.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "주소를 해제하지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card card-lg stack">
      <h2>알림용 이메일</h2>
      <p className="help">로그인 이메일과 별도로 등록해요. 주소를 확인한 뒤 일정 알림을 보내요.</p>
      {notificationEmail ? (
        <div className="row between">
          <div><strong>{notificationEmail}</strong><div className="muted small">{notificationEmailVerified ? "주소 확인 완료" : "주소 확인 전"}</div></div>
          <button className="btn btn-outline btn-sm" type="button" onClick={() => void remove()} disabled={busy}>이메일 알림 중지</button>
        </div>
      ) : <p className="muted small">등록된 알림용 이메일이 없어요. 인앱 알림은 계속 받을 수 있어요.</p>}
      <form className="stack" onSubmit={register}>
        <div className="field">
          <label htmlFor="notification-email">알림 받을 이메일</label>
          <input id="notification-email" className="input" type="email" required autoComplete="email" value={address} onChange={(event) => setAddress(event.target.value)} placeholder="확인할 수 있는 이메일 주소" />
        </div>
        <div><button className="btn btn-outline" type="submit" disabled={busy}>{notificationEmail ? "주소 변경 또는 확인 메일 다시 받기" : "확인 메일 받기"}</button></div>
      </form>
      {message && <p className="help" role="status">{message}</p>}
      {error && <p className="help is-error" role="alert">{error}</p>}
    </section>
  );
}
