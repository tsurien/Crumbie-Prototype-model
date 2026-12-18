"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "../../../_components/Icon";
import { useMockState } from "../../../_components/MockState";
import { EmptyState, Modal, PageHeader, PetAvatar } from "../../../_components/ui";
import {
  activities,
  ageText,
  diaries,
  fmtDate,
  healthNotes,
  medicalVisits,
  petLabel,
  photos,
  schedules,
  speciesLabel,
  statusLabel,
  weights,
  type PetStatus,
} from "../../../_mock/data";
import { PetForm } from "./_components/PetForm";

// Pet status and permanent deletion are planned for P2.
const SHOW_P2_PET_ACTIONS = false;

const statusMeta: Record<PetStatus, { title: string; desc: string }> = {
  living: { title: "함께 생활 중", desc: "모든 기능을 사용해요." },
  moved: { title: "양도·분양", desc: "앞으로의 일정과 알림은 멈추고, 지금까지의 기록은 모두 보관해요." },
  deceased: { title: "사망", desc: "앞으로의 일정과 알림은 멈추고, 지금까지의 기록은 모두 보관해요. 이름 뒤에 🌈를 붙여요." },
};

const deleteScope = [
  ["사진", `${photos.length}장`],
  ["다이어리와 전용 사진 사본", `${diaries.length}편`],
  ["활동·일정", `${activities.length + schedules.length}건`],
  ["몸무게·건강 메모·진료 이력", `${weights.length + healthNotes.length + medicalVisits.length}건`],
];

export default function PetManagementPage() {
  const { pet, everRegistered, savePet, setPetStatus, deletePet } = useMockState();
  const [modal, setModal] = useState<"edit" | "status" | "delete1" | "delete2" | null>(null);
  const [nextStatus, setNextStatus] = useState<PetStatus>("living");
  const [typed, setTyped] = useState("");
  const close = () => setModal(null);

  return (
    <>
      <PageHeader title="반려동물 관리" desc="내 계정 › 반려동물 관리" />

      <div className="stack" style={{ maxWidth: 720 }}>
        {pet && (
          <p className="help">이름·종류·나이는 서버에 저장돼요.</p>
        )}
        {pet ? (
          <>
            <section className={`card card-lg${pet.status !== "living" ? " is-memorial-card" : ""}`}>
              <div className="row" style={{ flexWrap: "nowrap", gap: "var(--space-4)", alignItems: "flex-start" }}>
                <PetAvatar pet={pet} size={64} />
                <div className="stack" style={{ gap: "var(--space-2)", flex: 1 }}>
                  <div className="row">
                    <h2>{petLabel(pet)}</h2>
                    {SHOW_P2_PET_ACTIONS && <span className="badge">{statusLabel[pet.status]}</span>}
                  </div>
                  <p className="muted small">
                    {speciesLabel[pet.species]} · {ageText(pet)}
                    {pet.birth && ` · ${fmtDate(pet.birth, true)} 출생`}{pet.adoption && ` · ${fmtDate(pet.adoption, true)} 입양`}
                  </p>
                  <div className="row">
                    <button className="btn btn-outline btn-sm" type="button" onClick={() => setModal("edit")}>
                      <Icon name="pencil" size={16} /> 정보 수정
                    </button>
                    {SHOW_P2_PET_ACTIONS && (
                      <>
                        <button
                          className="btn btn-outline btn-sm"
                          type="button"
                          onClick={() => {
                            setNextStatus(pet.status);
                            setModal("status");
                          }}
                        >
                          상태 변경
                        </button>
                        <button
                          className="btn btn-danger btn-sm"
                          type="button"
                          onClick={() => {
                            setTyped("");
                            setModal("delete1");
                          }}
                        >
                          영구 삭제
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            </section>
            <p className="help">
              한 계정에는 반려동물을 한 마리만, 한 번만 등록할 수 있어요.
            </p>
          </>
        ) : everRegistered ? (
          <EmptyState
            title="이 계정에서는 다시 등록할 수 없어요"
            desc="한 계정에는 반려동물을 한 번만 등록할 수 있어요. 다른 아이를 기록하려면 새 계정을 만들어 주세요."
            action={
              <Link href="/account" className="btn btn-outline">
                내 계정 보기
              </Link>
            }
          />
        ) : (
          <section className="card card-lg stack">
            <h2>반려동물 등록</h2>
            <div className="notice">
              <Icon name="info" />
              <span>한 계정에는 한 마리만, 한 번만 등록할 수 있어요. 등록한 뒤에는 다른 반려동물로 바꿀 수 없어요.</span>
            </div>
            <PetForm onSave={savePet} />
          </section>
        )}
      </div>

      {pet && modal === "edit" && (
        <Modal label="반려동물 정보 수정" onClose={close}>
          <h2>정보 수정</h2>
          <PetForm
            pet={pet}
            onCancel={close}
            onSave={async (next) => {
              await savePet(next);
              close();
            }}
          />
        </Modal>
      )}

      {/* 상태 변경 (FR-007, FR-008) */}
      {SHOW_P2_PET_ACTIONS && pet && modal === "status" && (
        <Modal label="상태 변경" onClose={close}>
          <h2>{petLabel(pet)}의 상태 변경</h2>
          <div className="stack" role="radiogroup" aria-label="반려동물 상태" style={{ gap: "var(--space-2)" }}>
            {(Object.keys(statusMeta) as PetStatus[]).map((s) => (
              <button key={s} type="button" role="radio" aria-checked={nextStatus === s} className="radio-card" onClick={() => setNextStatus(s)}>
                <span className="stack" style={{ gap: 2 }}>
                  <strong>{statusMeta[s].title}</strong>
                  <span className="muted small">{statusMeta[s].desc}</span>
                </span>
              </button>
            ))}
          </div>
          {nextStatus !== "living" && (
            <div className="notice is-memorial">
              <Icon name="info" />
              <span>기록은 삭제되지 않아요. 지난 기록을 보고 다이어리를 만들 수 있어요. 이 계정에 다른 반려동물을 등록할 수는 없어요.</span>
            </div>
          )}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={close}>
              취소
            </button>
            <button
              className="btn btn-primary"
              type="button"
              disabled={nextStatus === pet.status}
              onClick={() => {
                setPetStatus(nextStatus);
                close();
              }}
            >
              변경하기
            </button>
          </div>
        </Modal>
      )}

      {/* 영구 삭제 2단계 (FR-009) */}
      {SHOW_P2_PET_ACTIONS && pet && modal === "delete1" && (
        <Modal label="영구 삭제 1단계" alert onClose={close}>
          <span className="badge" style={{ justifySelf: "start" }}>
            단계 1 / 2
          </span>
          <h2>{petLabel(pet)}의 기록을 영구 삭제할까요?</h2>
          <p className="muted">아래 기록과 파일이 모두 삭제되고 되돌릴 수 없어요.</p>
          <ul className="card" style={{ background: "var(--color-surface-muted)" }}>
            {deleteScope.map(([k, v]) => (
              <li key={k} className="row between small" style={{ padding: "4px 0" }}>
                <span className="muted">{k}</span>
                <b className="num">{v}</b>
              </li>
            ))}
          </ul>
          <div className="notice is-danger">
            <Icon name="alert" />
            <span>삭제한 뒤에도 이 계정에는 다른 반려동물을 등록할 수 없어요.</span>
          </div>
          {pet.status === "living" && <p className="help">곁을 떠났다면 삭제하지 않고 상태만 바꿔 기록을 보관할 수 있어요.</p>}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={close}>
              취소
            </button>
            <button className="btn btn-danger" type="button" onClick={() => setModal("delete2")}>
              계속하기
            </button>
          </div>
        </Modal>
      )}
      {SHOW_P2_PET_ACTIONS && pet && modal === "delete2" && (
        <Modal label="영구 삭제 2단계" alert onClose={close}>
          <span className="badge" style={{ justifySelf: "start" }}>
            단계 2 / 2
          </span>
          <h2>마지막으로 확인할게요</h2>
          <div className="field">
            <label htmlFor="confirm-name">확인을 위해 반려동물 이름 “{pet.name}”을 입력해 주세요.</label>
            <input id="confirm-name" className="input" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </div>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={() => setModal("delete1")}>
              이전
            </button>
            <button
              className="btn btn-danger is-filled"
              type="button"
              disabled={typed !== pet.name}
              onClick={() => {
                deletePet();
                close();
              }}
            >
              영구 삭제하기
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
