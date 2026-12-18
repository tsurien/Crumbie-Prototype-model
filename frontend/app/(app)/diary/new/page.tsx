"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useRef, useState } from "react";
import { usePetId } from "../../../_components/MockState";
import { PageHeader } from "../../../_components/ui";
import { ApiError, newKey, post } from "../../../_lib/api";
import { parseIso, toIso, todayIso } from "../../../_lib/dates";
import type { DiaryCreateOut } from "../../../_lib/types";
import { firstParam, type SearchParams } from "../../../_mock/data";

export default function NewDiaryPage({ searchParams }: { searchParams: SearchParams }) {
  const query = use(searchParams);
  const today = todayIso();
  const first = parseIso(today); first.setDate(first.getDate() - 6);
  const [start, setStart] = useState(firstParam(query.from) ?? toIso(first));
  const [end, setEnd] = useState(firstParam(query.to) ?? today);
  const [topic, setTopic] = useState(firstParam(query.topic) ?? "");
  const [count, setCount] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<string | null>(null);
  const petId = usePetId(); const router = useRouter();
  const changed = () => { setCount(null); setError(""); key.current = null; };
  const submit = async (confirm: boolean) => {
    if (!start || !end || start > end) { setError("기간을 확인해 주세요."); return; }
    setBusy(true); setError("");
    key.current ??= newKey();
    try {
      const result = await post<DiaryCreateOut>(`/pets/${petId}/diaries`, { period_start: start, period_end: end, topic: topic.trim(), confirm_large_range: confirm }, key.current);
      if (result.status === "range_confirm") { setCount(result.record_count); key.current = null; }
      else if (result.diary_id) router.push(`/diary/${result.diary_id}`);
      else throw new Error("missing id");
    } catch (e) { setError(e instanceof ApiError ? e.message : "다이어리를 만들지 못했어요."); }
    finally { setBusy(false); }
  };
  return <>
    <PageHeader title="다이어리 만들기" desc="기간과 주제를 정하면 저장된 기록을 바탕으로 초안을 만들어요." />
    <div className="card stack" style={{ maxWidth: 680 }}>
      <label className="stack" style={{ gap: 6 }}>시작일<input className="input" type="date" required value={start} onChange={(e) => { setStart(e.target.value); changed(); }} /></label>
      <label className="stack" style={{ gap: 6 }}>끝일<input className="input" type="date" required value={end} onChange={(e) => { setEnd(e.target.value); changed(); }} /></label>
      <label className="stack" style={{ gap: 6 }}>주제 <span className="muted small">선택 사항</span><input className="input" maxLength={100} placeholder="예: 산책, 여행" value={topic} onChange={(e) => { setTopic(e.target.value); changed(); }} /></label>
      <p className="help">초안을 확인하고 직접 저장하기 전까지 목록에 표시되지 않아요.</p>
      {error && <p className="notice is-danger" role="alert">{error}</p>}
      {count !== null && <div className="notice is-warm" role="status">기록 {count}건을 확인해야 해요. 기간을 줄이거나 그대로 초안을 만들어 주세요.</div>}
      <div className="row"><Link href="/diary" className="btn btn-ghost">취소</Link>
        <button className="btn btn-primary" disabled={busy} onClick={() => void submit(count !== null)}>{busy ? "요청 중…" : count !== null ? "이 범위로 만들기" : "초안 만들기"}</button>
      </div>
    </div>
  </>;
}
