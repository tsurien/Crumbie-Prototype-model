"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ApiError, api, get, newKey, post } from "../_lib/api";
import type { DocDraft, DocumentOut, VisitItem, VisitKind } from "../_lib/types";
import { Icon } from "./Icon";

const KIND_LABEL: Record<VisitKind, string> = { consultation: "진료", test: "검사", prescription: "처방", vaccination: "접종" };
const REASON_LABEL: Record<string, string> = {
  low_confidence: "글자가 흐려서 잘못 읽었을 수 있어요",
  possible_identifier: "전화번호·주소 같은 정보가 남아 있을 수 있어요",
};

type Form = { visited_on: string; hospital_name: string; kind: VisitKind; summary: string; weight_kg: string; items: VisitItem[] };

const toForm = (d: DocDraft): Form => ({
  visited_on: d.visited_on ?? "",
  hospital_name: d.hospital_name,
  kind: d.kind,
  summary: d.summary,
  weight_kg: d.weight_kg === null ? "" : String(d.weight_kg),
  items: d.items,
});

/** Uploads one medical document photo. The server reads it and returns a draft; nothing is saved yet. */
export async function uploadDocument(petId: string, file: File, key: string): Promise<DocumentOut> {
  const form = new FormData();
  form.append("file", file);
  return api<DocumentOut>("POST", `/pets/${petId}/medical-documents`, { form, idempotencyKey: key });
}

/**
 * Review flow for one medical document: privacy check -> edit what was read -> approve (FR-030).
 * The original photo is already deleted by the server when the draft is shown.
 */
export function DocumentReview({ petId, docId, onChange }: { petId: string; docId: string; onChange?: (doc: DocumentOut) => void }) {
  const [doc, setDoc] = useState<DocumentOut | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = `/pets/${petId}/medical-documents/${docId}`;

  const accept = useCallback(
    (next: DocumentOut) => {
      setDoc(next);
      if (next.status === "review" && next.draft) setForm((f) => f ?? toForm(next.draft as DocDraft));
      onChange?.(next);
    },
    [onChange],
  );

  useEffect(() => {
    get<DocumentOut>(base)
      .then(accept)
      .catch((e) => setError(e instanceof ApiError ? e.message : "문서를 불러오지 못했어요."));
  }, [base, accept]);

  const run = async (job: () => Promise<DocumentOut | void>) => {
    setBusy(true);
    setError("");
    try {
      const next = await job();
      if (next) accept(next);
      else accept(await get<DocumentOut>(base));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했어요. 다시 눌러 주세요.");
    } finally {
      setBusy(false);
    }
  };

  const approve = () => {
    if (!form) return;
    void run(() =>
      api<DocumentOut>("POST", `${base}/approve`, {
        idempotencyKey: newKey(),
        json: {
          acknowledge_duplicate: ack,
          fields: {
            visited_on: form.visited_on || null,
            hospital_name: form.hospital_name.trim(),
            kind: form.kind,
            summary: form.summary.trim(),
            weight_kg: form.weight_kg.trim() === "" ? null : form.weight_kg.trim(),
            items: form.items.filter((i) => i.name.trim() !== "").map((i) => ({ name: i.name.trim(), value: i.value.trim(), note: i.note.trim() })),
          },
        },
      }),
    );
  };

  if (!doc) return error ? <p className="help is-error" role="alert">{error}</p> : <p className="muted small">문서를 불러오는 중이에요…</p>;

  if (doc.status === "approved")
    return (
      <div className="proposal is-saved">
        <strong>진료 이력에 저장했어요</strong>
        <p className="small muted">원본 사진은 이미 지웠어요.</p>
        <Link href="/health" className="btn btn-outline btn-sm" style={{ justifySelf: "start" }}>
          건강관리에서 보기
        </Link>
      </div>
    );
  if (doc.status === "rejected") return <div className="notice"><Icon name="info" /><span>저장하지 않고 취소했어요. 원본과 읽은 내용은 모두 지웠어요.</span></div>;
  if (doc.status === "expired") return <div className="notice"><Icon name="info" /><span>시간이 지나 자동으로 지웠어요. 사진을 다시 올려 주세요.</span></div>;
  if (doc.status === "failed")
    return (
      <div className="notice is-danger" role="alert">
        <Icon name="alert" />
        <span>{doc.error_code === "no_text_found" ? "문서에서 글자를 찾지 못했어요." : "문서를 정리하지 못했어요."} 사진을 다시 올려 주세요.</span>
      </div>
    );

  if (doc.status === "needs_confirmation")
    return (
      <div className="proposal">
        <strong>1. 개인정보 확인</strong>
        <p className="small">가리고도 확실하지 않은 부분이 있어 다음 단계로 보내지 않고 기다리고 있어요.</p>
        <ul className="small" style={{ paddingLeft: "var(--space-4)", listStyle: "disc" }}>
          {doc.masking.needs_confirmation.map((r) => (
            <li key={r}>{REASON_LABEL[r] ?? r}</li>
          ))}
        </ul>
        <p className="help">가린 정보 {doc.masking.masked_count}곳. 계속하면 가린 글자만 AI가 읽어요.</p>
        <div className="row">
          <button className="btn btn-primary btn-sm" type="button" disabled={busy} onClick={() => void run(() => post<DocumentOut>(`${base}/confirm-masking`, { proceed: true }))}>
            가리고 계속하기
          </button>
          <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void run(() => post<DocumentOut>(`${base}/confirm-masking`, { proceed: false }))}>
            취소
          </button>
        </div>
        {error && <p className="help is-error" role="alert">{error}</p>}
      </div>
    );

  if (!form) return null;
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm({ ...form, [k]: v });
  const setItem = (i: number, patch: Partial<VisitItem>) => set("items", form.items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const dup = doc.duplicates.length > 0;

  return (
    <form
      className="proposal stack"
      onSubmit={(e) => {
        e.preventDefault();
        approve();
      }}
    >
      <strong>읽은 내용 검토</strong>
      <p className="help">아직 저장하지 않았어요. 고칠 곳을 고친 뒤 승인하면 진료 이력으로 저장해요. 가린 정보 {doc.masking.masked_count}곳.</p>
      <div className="field">
        <label htmlFor={`d-date-${docId}`}>진료일</label>
        <input id={`d-date-${docId}`} className="input" type="date" required value={form.visited_on} onChange={(e) => set("visited_on", e.target.value)} />
        {!form.visited_on && <span className="help is-error">날짜를 읽지 못했어요. 직접 입력해 주세요.</span>}
      </div>
      <div className="field">
        <label htmlFor={`d-hosp-${docId}`}>병원</label>
        <input id={`d-hosp-${docId}`} className="input" value={form.hospital_name} onChange={(e) => set("hospital_name", e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor={`d-kind-${docId}`}>종류</label>
        <select id={`d-kind-${docId}`} className="input" value={form.kind} onChange={(e) => set("kind", e.target.value as VisitKind)}>
          {(Object.keys(KIND_LABEL) as VisitKind[]).map((k) => (
            <option key={k} value={k}>
              {KIND_LABEL[k]}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={`d-sum-${docId}`}>내용</label>
        <input id={`d-sum-${docId}`} className="input" maxLength={500} value={form.summary} onChange={(e) => set("summary", e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor={`d-w-${docId}`}>몸무게 (kg, 없으면 비우기)</label>
        <input id={`d-w-${docId}`} className="input" type="number" step="0.01" min="0.05" max="150" value={form.weight_kg} onChange={(e) => set("weight_kg", e.target.value)} />
      </div>
      <fieldset className="stack" style={{ gap: "var(--space-2)", border: 0, padding: 0 }}>
        <legend className="small muted">항목</legend>
        {form.items.map((it, i) => (
          <div key={i} className="row" style={{ flexWrap: "nowrap" }}>
            <input className="input" aria-label={`항목 ${i + 1} 이름`} placeholder="이름" value={it.name} onChange={(e) => setItem(i, { name: e.target.value })} />
            <input className="input" aria-label={`항목 ${i + 1} 값`} placeholder="값" value={it.value} onChange={(e) => setItem(i, { value: e.target.value })} />
            <button className="icon-btn" type="button" aria-label={`항목 ${i + 1} 지우기`} onClick={() => set("items", form.items.filter((_, j) => j !== i))}>
              <Icon name="x" size={16} />
            </button>
          </div>
        ))}
        <button className="btn btn-ghost btn-sm" type="button" style={{ justifySelf: "start" }} onClick={() => set("items", [...form.items, { name: "", value: "", note: "" }])}>
          <Icon name="plus" size={16} /> 항목 추가
        </button>
      </fieldset>
      {dup && (
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          같은 날 비슷한 진료 이력이 이미 있어요 ({doc.duplicates.map((d) => d.hospital_name || "병원 이름 없음").join(", ")}). 그래도 저장할게요.
        </label>
      )}
      {error && <p className="help is-error" role="alert">{error}</p>}
      <div className="row">
        <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !form.visited_on || (dup && !ack)}>
          승인하고 저장
        </button>
        <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void run(async () => void (await post<void>(`${base}/cancel`)))}>
          저장하지 않기
        </button>
      </div>
    </form>
  );
}
