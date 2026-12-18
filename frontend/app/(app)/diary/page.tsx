"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Icon } from "../../_components/Icon";
import { usePetId } from "../../_components/MockState";
import { EmptyState, Modal, PageHeader } from "../../_components/ui";
import { ApiError, del, get } from "../../_lib/api";
import type { DiaryPending, DiarySummary, Page } from "../../_lib/types";

export default function DiaryListPage() {
  const petId = usePetId();
  const [items, setItems] = useState<DiarySummary[]>([]);
  const [pending, setPending] = useState<DiaryPending[]>([]);
  const [pendingCursor, setPendingCursor] = useState<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const target = [...items, ...pending].find((item) => item.id === confirmId);
  const load = useCallback(async (next: string | null) => {
    setError("");
    try {
      const page = await get<Page<DiarySummary>>(`/pets/${petId}/diaries`, { limit: 30, cursor: next });
      setItems((previous) => next ? [...previous, ...page.items] : page.items);
      setCursor(page.next_cursor);
    } catch (e) { setError(e instanceof ApiError ? e.message : "다이어리를 불러오지 못했어요."); }
    finally { setLoading(false); }
  }, [petId]);
  const loadPending = useCallback(async (next: string | null) => {
    try {
      const page = await get<Page<DiaryPending>>(`/pets/${petId}/diaries/pending`, { limit: 30, cursor: next });
      setPending((previous) => next ? [...previous, ...page.items] : page.items);
      setPendingCursor(page.next_cursor);
    } catch (e) { setError(e instanceof ApiError ? e.message : "초안을 불러오지 못했어요."); }
  }, [petId]);
  useEffect(() => { void load(null); void loadPending(null); }, [load, loadPending]);
  const remove = async () => {
    if (!target) return;
    setBusy(true); setError("");
    try {
      await del(`/pets/${petId}/diaries/${target.id}`);
      setItems((previous) => previous.filter((item) => item.id !== target.id));
      setPending((previous) => previous.filter((item) => item.id !== target.id));
      setConfirmId(null);
    } catch (e) { setError(e instanceof ApiError ? e.message : "삭제하지 못했어요."); }
    finally { setBusy(false); }
  };
  return <>
    <PageHeader title="다이어리" desc="원하는 기간의 기록으로 만든 성장 이야기를 모아봐요." actions={<>
      <Link href="/chat" className="btn btn-outline"><Icon name="chat" /> 챗봇으로 만들기</Link>
      <Link href="/diary/new" className="btn btn-primary"><Icon name="book" /> 다이어리 만들기</Link>
    </>} />
    {error && <div className="notice is-danger" role="alert">{error} <button className="btn btn-ghost btn-sm" onClick={() => void load(null)}>다시 불러오기</button></div>}
    {pending.length > 0 && <section className="card stack" style={{ marginBottom: "var(--space-4)" }}>
      <h2>만드는 중인 다이어리</h2><p className="muted small">아직 저장하지 않은 초안이에요. 열어서 확인하고 저장해 주세요.</p>
      <ul className="list">{pending.map((item) => <li key={item.id} className="row between">
        <Link href={`/diary/${item.id}`} className="stack" style={{ gap: 4, flex: 1 }}>
          <strong>{item.title || item.topic || "다이어리 초안"}</strong>
          <span className="small muted">{item.period_start} ~ {item.period_end}</span>
          <span className="badge">{item.status === "generating" ? "생성 중" : item.status === "draft" ? "검토 필요" : "생성 실패"}</span>
        </Link>
        <button className="icon-btn" aria-label="초안 삭제" onClick={() => setConfirmId(item.id)}><Icon name="trash" size={18} /></button>
      </li>)}</ul>
      {pendingCursor && <button className="btn btn-outline btn-sm" onClick={() => void loadPending(pendingCursor)}>초안 더 보기</button>}
    </section>}
    {loading ? <p className="muted">불러오는 중이에요…</p> : items.length === 0 && !error ?
      <EmptyState title="저장한 다이어리가 없어요" desc="기간을 골라 초안을 만들고 확인한 뒤 저장해 보세요." action={<Link href="/diary/new" className="btn btn-primary">다이어리 만들기</Link>} /> :
      <ul className="stack">{items.map((item) => <li key={item.id} className="card diary-card">
        <Link href={`/diary/${item.id}`} aria-label={`${item.title} 열기`} className="polaroid" style={{ width: 90, height: 90 }}>
          {item.cover_photo_url ? /* eslint-disable-next-line @next/next/no-img-element -- signed backend photo */
            <img src={item.cover_photo_url} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : <span aria-hidden="true">📖</span>}
        </Link>
        <Link href={`/diary/${item.id}`} className="stack" style={{ gap: 4, minWidth: 0 }}>
          <strong className="ellipsis section-hand">{item.title}</strong>
          <span className="muted small num">{item.period_start} ~ {item.period_end}</span>
          {item.topic && <span className="badge badge-info" style={{ justifySelf: "start", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis" }} title={item.topic}>#{item.topic}</span>}
        </Link>
        <button className="icon-btn" aria-label={`${item.title} 삭제`} onClick={() => setConfirmId(item.id)}><Icon name="trash" size={18} /></button>
      </li>)}</ul>}
    {cursor && <button className="btn btn-outline" onClick={() => void load(cursor)}>더 보기</button>}
    {target && <Modal label="다이어리 삭제" alert onClose={() => setConfirmId(null)}>
      <h2>다이어리를 삭제할까요?</h2>
      <p className="muted">“{target.title || target.topic || "다이어리 초안"}”과 다이어리 사진 사본, 공유 링크가 삭제돼요. 사진첩의 원본과 활동 기록은 남아요.</p>
      {error && <p role="alert">{error}</p>}
      <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn btn-ghost" onClick={() => setConfirmId(null)}>취소</button>
      <button className="btn btn-danger is-filled" disabled={busy} onClick={() => void remove()}>{busy ? "삭제 중…" : "삭제하기"}</button></div>
    </Modal>}
  </>;
}
