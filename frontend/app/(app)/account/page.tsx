"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "../../_components/Icon";
import { useMockState } from "../../_components/MockState";
import { Modal, PageHeader } from "../../_components/ui";
import { NotificationEmailPanel } from "./_components/NotificationEmailPanel";

/** 내 계정: 상단 우측 프로필에서 들어온다 (FR-003, FR-057) */
export default function AccountPage() {
  const router = useRouter();
  const { email, pet, everRegistered, logout, withdraw } = useMockState();
  const [step, setStep] = useState<1 | 2 | null>(null); // 탈퇴 확인 단계
  const [agree, setAgree] = useState(false);
  return (
    <>
      <PageHeader title="내 계정" desc="계정과 반려동물 정보를 관리해요." />

      <div className="stack-lg" style={{ maxWidth: 720 }}>
        <section className="card card-lg stack">
          <h2>계정 정보</h2>
          <div className="row between">
            <div>
              <div className="muted small">로그인 제공자</div>
              <strong>Google · 카카오</strong>
            </div>
            <span className="badge badge-info">연동 예정</span>
          </div>
          <p className="help">현재 계정은 로컬 개발용 이메일 로그인입니다. Google·카카오 OAuth는 15단계에서 연결해요.</p>
          <div className="card" style={{ background: "var(--color-surface-muted)" }}>
            <div className="muted small">로컬 테스트 계정</div>
            <strong>{email}</strong>
          </div>
          <div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void logout()}>
              <Icon name="logout" size={18} /> 로그아웃
            </button>
          </div>
        </section>

        <NotificationEmailPanel />

        <Link href="/account/pets" className="card row" style={{ flexWrap: "nowrap", gap: "var(--space-3)" }}>
          <span className="date-box" style={{ background: "var(--color-primary-soft)", color: "var(--color-primary)" }}>
            <Icon name="paw" size={24} />
          </span>
          <div style={{ flex: 1 }}>
            <strong>반려동물 관리</strong>
            <div className="muted small">
              {pet ? pet.name : everRegistered ? "등록된 반려동물이 없어요" : "아직 등록하지 않았어요"}
            </div>
          </div>
          <Icon name="right" />
        </Link>

        <section className="card card-lg stack">
          <h2>회원 탈퇴</h2>
          <p className="muted">탈퇴하면 계정과 모든 기록이 바로 삭제되고 되돌릴 수 없어요.</p>
          <div>
            <button
              className="btn btn-danger"
              type="button"
              onClick={() => {
                setAgree(false);
                setStep(1);
              }}
            >
              회원 탈퇴
            </button>
          </div>
        </section>
      </div>

      {step === 1 && (
        <Modal label="회원 탈퇴 안내" alert onClose={() => setStep(null)}>
          <span className="badge" style={{ justifySelf: "start" }}>
            단계 1 / 2
          </span>
          <h2>탈퇴하면 모두 삭제돼요</h2>
          <ul className="stack small" style={{ gap: "var(--space-2)", paddingLeft: "var(--space-4)", listStyle: "disc" }}>
            <li>사진 원본, 다이어리와 다이어리 전용 사진 사본</li>
            <li>활동, 일정, 몸무게, 건강 메모, 진료 이력</li>
            <li>챗봇 대화, 받은 알림, 예약된 알림</li>
            <li>반려동물 정보와 등록 이력, 계정 정보</li>
          </ul>
          <div className="notice is-danger">
            <Icon name="alert" />
            <span>유예기간이 없고 복구할 수 없어요. 이 계정으로 다시 로그인할 수도 없어요. 법에 따라 보관해야 하는 정보만 따로 보관해요.</span>
          </div>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={() => setStep(null)}>
              취소
            </button>
            <button className="btn btn-danger" type="button" onClick={() => setStep(2)}>
              계속하기
            </button>
          </div>
        </Modal>
      )}
      {step === 2 && (
        <Modal label="회원 탈퇴 최종 확인" alert onClose={() => setStep(null)}>
          <span className="badge" style={{ justifySelf: "start" }}>
            단계 2 / 2
          </span>
          <h2>정말 지금 탈퇴할까요?</h2>
          <p className="help">소셜 제공자 재인증과 실제 데이터 삭제는 로그인 연동 후 적용해요. 현재 확인 동작은 로그아웃만 합니다.</p>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              void withdraw().then(() => router.push("/login"));
            }}
          >
            <div className="notice">
              <Icon name="info" />
              <span>탈퇴 단계에서 Google 또는 카카오 계정으로 본인 확인을 진행할 예정이에요. 현재 OAuth 연동 전이라 실제 탈퇴는 아직 사용할 수 없어요.</span>
            </div>
            <label className="row small" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
              <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
              <span>모든 기록이 바로 삭제되고 복구할 수 없다는 점을 확인했어요.</span>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn btn-ghost" type="button" onClick={() => setStep(null)}>
                취소
              </button>
              <button className="btn btn-danger is-filled" type="submit" disabled={!agree}>
                지금 탈퇴하기
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
