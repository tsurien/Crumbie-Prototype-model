"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "../_lib/api";
import { Icon } from "../_components/Icon";
import { useMockState } from "../_components/MockState";
import { Mascot } from "../_components/ui";

export default function LoginPage() {
  const router = useRouter();
  const { withdrawn, login, signup } = useMockState();
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [socialNotice, setSocialNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const isSignup = mode === "signup";
  const mismatch = isSignup && confirm !== "" && password !== confirm;

  const changeMode = (next: "login" | "signup") => {
    setMode(next);
    setPassword("");
    setConfirm("");
    setError("");
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || (isSignup && password !== confirm)) return;
    setBusy(true);
    setError("");
    try {
      if (isSignup) {
        await signup(email.trim(), password, confirm);
        router.push("/account/pets"); // 가입 직후에는 반려동물이 0마리이므로 등록부터 안내한다
      } else {
        await login(email.trim(), password);
        router.push("/");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "요청을 처리하지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <section className="auth-hero">
        <Mascot size={88} />
        <h1>
          반려동물과의 하루,
          <br />
          작은 조각까지 모아
          <br />
          이야기로 구워드려요
        </h1>
        <ul className="stack" style={{ gap: "var(--space-2)" }}>
          <li>📷 사진 한 장과 한 줄이면 기록 끝</li>
          <li>🎙️ 글·사진·음성, 편한 방법으로 알려주면 크럼비가 정리</li>
          <li>📖 “지난주 여행 일지 만들어줘” 한마디로 성장 다이어리 완성</li>
        </ul>
      </section>

      <section className="auth-form">
        <form className="card card-lg stack" onSubmit={(e) => void submit(e)}>
          {withdrawn && (
            <div className="notice" role="status">
              <Icon name="info" />
              <span>탈퇴가 완료됐어요. 이 계정으로는 다시 로그인할 수 없어요.</span>
            </div>
          )}
          <div className="stack">
            <h2>크럼비 시작하기</h2>
            <button type="button" className="btn btn-outline btn-block" onClick={() => setSocialNotice("Google 로그인은 15단계에서 연결할 예정이에요. 지금은 아래 개발용 로그인으로 시연할 수 있어요.")}>Google로 계속</button>
            <button type="button" className="btn btn-outline btn-block" onClick={() => setSocialNotice("카카오 로그인은 15단계에서 연결할 예정이에요. 지금은 아래 개발용 로그인으로 시연할 수 있어요.")}>카카오로 계속</button>
            <p className="help">Google·카카오 로그인 전용 화면 목업 · 실제 OAuth 연동은 15단계 예정</p>
            {socialNotice && <p className="notice" role="status">{socialNotice}</p>}
          </div>
          <details className="stack">
            <summary className="link">로컬 개발용 이메일 계정으로 시연</summary>
            <div className="stack" style={{ paddingTop: "var(--space-3)" }}>
          <div className="seg" role="group" aria-label="로컬 테스트 로그인 또는 가입" style={{ justifySelf: "start" }}>
            <button type="button" aria-pressed={!isSignup} onClick={() => changeMode("login")}>
              로그인
            </button>
            <button type="button" aria-pressed={isSignup} onClick={() => changeMode("signup")}>
              회원가입
            </button>
          </div>
          <h2>{isSignup ? "크럼비와 함께 시작해요" : "다시 만나서 반가워요"}</h2>
          <div className="field">
            <label htmlFor="email">이메일</label>
            <input id="email" className="input" type="email" placeholder="you@example.com" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            {isSignup && <span className="help">일정 알림을 이 주소로 보내요. 인증 메일은 보내지 않으니 정확히 입력해 주세요.</span>}
          </div>
          <div className="field">
            <label htmlFor="pw">비밀번호</label>
            <input
              id="pw"
              className="input"
              type="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {!isSignup && <span className="help">비밀번호를 잊었을 때 재설정하는 기능은 아직 제공하지 않아요.</span>}
          </div>
          {isSignup && (
            <div className="field">
              <label htmlFor="pw2">비밀번호 확인</label>
              <input
                id="pw2"
                className="input"
                type="password"
                autoComplete="new-password"
                required
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                aria-invalid={mismatch}
                aria-describedby="pw2-help"
              />
              <span id="pw2-help" className={`help${mismatch ? " is-error" : ""}`} role={mismatch ? "alert" : undefined}>
                {mismatch ? "비밀번호가 서로 달라요. 다시 확인해 주세요." : "같은 비밀번호를 한 번 더 입력해 주세요."}
              </span>
            </div>
          )}
          {error && (
            <p className="help is-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={mismatch || busy}>
            {isSignup ? "가입하기" : "로그인하기"}
          </button>
          <p className="help">사진·다이어리·건강 기록은 로그인한 본인만 볼 수 있어요.</p>
            </div>
          </details>
        </form>
      </section>
    </div>
  );
}
