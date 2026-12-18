"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../_components/Icon";
import { usePetId } from "../../../_components/MockState";
import { Modal } from "../../../_components/ui";
import { ApiError, del, get, newKey, patch, post } from "../../../_lib/api";
import type { Diary, DiaryCandidate, DiaryParagraph, DiaryShare, Page, PhotoOut } from "../../../_lib/types";

const message = (e: unknown, fallback: string) => e instanceof ApiError ? e.message : fallback;
const failureText = (code: string | null) => {
  if (code === "no_records") return "선택한 기간에 저장된 기록이 없어요. 기록을 추가하거나 기간을 바꿔 주세요.";
  if (code === "no_matching_records") return "주제와 일치하는 기록을 찾지 못했어요. 주제를 바꿔 다시 만들어 주세요.";
  if (code === "diary_generation_limit") return "기록 범위가 너무 넓어요. 기간을 줄여 다시 만들어 주세요.";
  if (code === "ai_budget_exceeded") return "AI 사용 한도를 초과했어요. 한도 확인 후 다시 시도해 주세요.";
  if (code === "ai_unavailable") return "AI 응답이 지연되고 있어요. 잠시 후 다시 시도해 주세요.";
  if (code === "ai_misconfigured") return "AI 설정을 확인한 뒤 다시 시도해 주세요.";
  return "초안을 완성하지 못했어요. 기간이나 주제를 바꿔 다시 시도해 주세요.";
};

export default function DiaryDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const petId = usePetId(); const router = useRouter();
  const base = `/pets/${petId}/diaries/${id}`;
  const [diary, setDiary] = useState<Diary | null>(null);
  const [title, setTitle] = useState("");
  const [paragraphs, setParagraphs] = useState<DiaryParagraph[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [photoChoices, setPhotoChoices] = useState<DiaryCandidate[]>([]);
  const [photoCursor, setPhotoCursor] = useState<string | null>(null);
  const [loadingPhotos, setLoadingPhotos] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [includeBody, setIncludeBody] = useState(true);
  const [sharedPhotos, setSharedPhotos] = useState<string[]>([]);
  const [links, setLinks] = useState<DiaryShare[]>([]);
  const [newUrl, setNewUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const initialized = useRef(false);
  const approveKey = useRef<string | null>(null);
  const loadPhotos = useCallback(async (start: string, end: string, cursor: string | null) => {
    setLoadingPhotos(true);
    try {
      const page = await get<Page<PhotoOut>>(`/pets/${petId}/photos`, { from: start, to: end, limit: 24, cursor });
      const fetched = page.items.map((photo) => ({ id: photo.id, url: photo.thumbnail_url, caption: photo.comment, date: photo.activity_date }));
      setPhotoChoices((previous) => {
        const all = new Map(previous.map((photo) => [photo.id, photo]));
        fetched.forEach((photo) => all.set(photo.id, photo));
        return Array.from(all.values());
      });
      setPhotoCursor(page.next_cursor);
    } catch (e) { setError(message(e, "다른 사진을 불러오지 못했어요.")); }
    finally { setLoadingPhotos(false); }
  }, [petId]);
  const loadLinks = useCallback(async () => {
    try { setLinks(await get<DiaryShare[]>(`${base}/share-links`)); }
    catch (e) { setError(message(e, "공유 링크를 불러오지 못했어요.")); }
  }, [base]);
  useEffect(() => {
    let live = true; let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const item = await get<Diary>(base);
        if (!live) return;
        setDiary(item);
        if (item.status !== "generating" && !initialized.current) {
          initialized.current = true; setTitle(item.title); setParagraphs(item.paragraphs);
          setSelected(item.candidates.map((photo) => photo.id));
          setPhotoChoices(item.candidates);
          setSharedPhotos(item.photos.map((photo) => photo.id));
          if (item.status === "draft") { setEditing(true); void loadPhotos(item.period_start, item.period_end, null); }
          if (item.status === "approved") void loadLinks();
        }
        if (item.status === "generating") timer = setTimeout(load, 3000);
      } catch (e) { if (live) setError(message(e, "다이어리를 불러오지 못했어요.")); }
    };
    void load();
    return () => { live = false; if (timer) clearTimeout(timer); };
  }, [base, loadLinks, loadPhotos]);
  const resetKey = () => { approveKey.current = null; };
  const updateText = (index: number, text: string) => {
    setParagraphs((previous) => previous.map((p, i) => i === index ? { ...p, text } : p)); resetKey();
  };
  const save = async () => {
    if (!diary || !title.trim() || !paragraphs.length || paragraphs.some((p) => !p.text.trim())) { setError("제목과 내용을 입력해 주세요."); return; }
    setBusy(true); setError("");
    try {
      let result: Diary;
      if (diary.status === "draft") {
        approveKey.current ??= newKey();
        result = await post<Diary>(`${base}/approve`, { title, paragraphs, photo_ids: selected }, approveKey.current);
      } else result = await patch<Diary>(base, { title, paragraphs });
      setDiary(result); setTitle(result.title); setParagraphs(result.paragraphs); setEditing(false);
      setSharedPhotos(result.photos.map((photo) => photo.id));
      await loadLinks();
    } catch (e) { setError(message(e, "저장하지 못했어요. 다시 시도해 주세요.")); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true); setError("");
    try { await del(base); router.push("/diary"); }
    catch (e) { setError(message(e, "삭제하지 못했어요.")); setBusy(false); }
  };
  const exportPdf = async () => {
    setBusy(true); setError("");
    try {
      const response = await fetch(`/api/v1${base}/export.pdf`, { credentials: "include" });
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob()); const anchor = document.createElement("a");
      anchor.href = url; anchor.download = "diary.pdf"; anchor.click(); URL.revokeObjectURL(url);
    } catch { setError("PDF를 만들지 못했어요. 다시 시도해 주세요."); }
    finally { setBusy(false); }
  };
  const createLink = async () => {
    setBusy(true); setError(""); setNewUrl(""); setCopied(false);
    try {
      const result = await post<DiaryShare>(`${base}/share-links`, { include_title: true, include_body: includeBody, photo_ids: sharedPhotos, expires_in_days: 7 });
      setNewUrl(result.url ?? ""); await loadLinks();
    } catch (e) { setError(message(e, "공유 링크를 만들지 못했어요.")); }
    finally { setBusy(false); }
  };
  const revoke = async (linkId: string) => {
    setBusy(true); setError("");
    try { await del(`${base}/share-links/${linkId}`); setNewUrl(""); await loadLinks(); }
    catch (e) { setError(message(e, "공유를 해제하지 못했어요.")); }
    finally { setBusy(false); }
  };
  const copyLink = async () => {
    try { await navigator.clipboard.writeText(newUrl); setCopied(true); }
    catch { setError("링크를 선택해 직접 복사해 주세요."); }
  };
  return <div className="stack-lg">
    <div className="row between"><Link href="/diary" className="btn btn-ghost btn-sm"><Icon name="left" size={18} /> 다이어리 목록</Link>
      {diary?.status === "approved" && !editing && <div className="row">
        <button className="btn btn-outline btn-sm" type="button" aria-haspopup="dialog" onClick={() => setSharing(true)}>공유 링크</button>
        <button className="btn btn-outline btn-sm" type="button" disabled={busy} onClick={() => void exportPdf()}>PDF 저장</button>
        <button className="btn btn-outline btn-sm" onClick={() => setEditing(true)}>수정</button>
        <button className="btn btn-danger btn-sm" onClick={() => setConfirmDelete(true)}>삭제</button>
      </div>}
    </div>
    {error && !sharing && <div className="notice is-danger" role="alert">{error}</div>}
    {!diary && !error && <p role="status">다이어리를 불러오는 중이에요…</p>}
    {diary?.status === "generating" && <div className="card stack" role="status"><h1>초안을 만들고 있어요</h1><p>저장된 기록을 확인하는 중이에요. 이 화면에서 완료 상태를 확인할 수 있어요.</p></div>}
    {diary?.status === "failed" && <div className="card stack"><h1>초안을 만들지 못했어요</h1><p>{failureText(diary.failure_code)}</p><Link href="/diary/new" className="btn btn-primary">다시 만들기</Link><button className="btn btn-ghost" onClick={() => setConfirmDelete(true)}>실패한 초안 삭제</button></div>}
    {diary && (diary.status === "draft" || diary.status === "approved") && <>
      <section className="card card-lg stack">
        <div className="row between"><span className="badge">{diary.status === "draft" ? "저장 전 초안" : "저장됨"}</span><span className="muted small">{diary.period_start} ~ {diary.period_end}</span></div>
        {diary.status === "draft" && <p className="notice">내용을 확인하고 원하는 대로 고쳐 주세요. 저장해야 다이어리 목록에 나타나요.</p>}
        {editing ? <>
          <label className="stack" style={{ gap: 6 }}>제목<input className="input" maxLength={100} value={title} onChange={(e) => { setTitle(e.target.value); resetKey(); }} /></label>
          {paragraphs.map((paragraph, index) => <label key={index} className="stack" style={{ gap: 6 }}>내용 {index + 1}<textarea className="input" rows={4} maxLength={3000} value={paragraph.text} onChange={(e) => updateText(index, e.target.value)} /></label>)}
          {diary.status === "draft" && (photoChoices.length > 0 || loadingPhotos) && <fieldset className="stack">
            <legend>다이어리에 보관할 사진 (최대 2장)</legend>
            <p className="help">선택한 {selected.length} / 2장 · 같은 기간의 사진 중 직접 고를 수 있어요. 다른 사진을 고르려면 기존 선택을 해제해 주세요.</p>
            <div className="row" style={{ flexWrap: "wrap" }}>{photoChoices.map((photo) => <label key={photo.id} className="stack" style={{ width: 160 }}>
              {/* eslint-disable-next-line @next/next/no-img-element -- signed backend image */}
              <img src={photo.url} alt={photo.caption || "선택할 사진"} style={{ width: "100%", aspectRatio: "1", objectFit: "cover", borderRadius: "var(--radius-sm)" }} />
              <span><input type="checkbox" checked={selected.includes(photo.id)} disabled={busy || (!selected.includes(photo.id) && selected.length >= 2)} onChange={(e) => { setSelected((prev) => e.target.checked ? [...prev, photo.id] : prev.filter((x) => x !== photo.id)); resetKey(); }} /> {photo.caption || photo.date}</span>
            </label>)}</div>
            {loadingPhotos && <p className="help" role="status">사진을 불러오는 중이에요…</p>}
            {photoCursor && <button type="button" className="btn btn-outline btn-sm" disabled={loadingPhotos} onClick={() => void loadPhotos(diary.period_start, diary.period_end, photoCursor)}>사진 더 보기</button>}
            <p className="help">저장할 때 사진 사본을 따로 보관해요.</p>
          </fieldset>}
          <div className="row"><button className="btn btn-primary" disabled={busy} onClick={() => void save()}>{busy ? "저장 중…" : "확인하고 저장"}</button>
            {diary.status === "approved" && <button className="btn btn-ghost" onClick={() => { setTitle(diary.title); setParagraphs(diary.paragraphs); setEditing(false); setError(""); }}>취소</button>}
          </div>
        </> : <><h1 className="section-hand">{diary.title}</h1>
          <div className="row" style={{ flexWrap: "wrap" }}>{diary.photos.map((photo) => <figure className="polaroid" key={photo.id} style={{ width: 220 }}>
            {/* eslint-disable-next-line @next/next/no-img-element -- signed backend image */}
            <img src={photo.url} alt={photo.caption || "다이어리 사진"} style={{ width: "100%", borderRadius: "var(--radius-sm)" }} /><figcaption className="polaroid-cap">{photo.caption}</figcaption>
          </figure>)}</div>
          {diary.paragraphs.map((paragraph, index) => <p key={index} style={{ whiteSpace: "pre-wrap" }}>{paragraph.text}</p>)}
        </>}
      </section>
      {diary.status === "approved" && !editing && sharing && <Modal label="다이어리 공유" onClose={() => setSharing(false)}>
        <div className="stack"><h2>다이어리 공유</h2>
          <p className="small muted">선택한 내용만 링크를 가진 사람에게 보여요.</p>
          <div className="card stack" style={{ background: "var(--color-surface-muted)" }}><strong>{diary.title}</strong><span className="small muted">제목은 항상 포함돼요.</span></div>
          <label><input type="checkbox" checked={includeBody} onChange={(e) => setIncludeBody(e.target.checked)} /> 본문</label>
          {diary.photos.map((photo, index) => <label key={photo.id}><input type="checkbox" checked={sharedPhotos.includes(photo.id)} onChange={(e) => setSharedPhotos((prev) => e.target.checked ? [...prev, photo.id] : prev.filter((x) => x !== photo.id))} /> 사진 {index + 1} {photo.caption}</label>)}
          <p className="help">공유 링크는 만든 날부터 7일 동안 열려요. 만료일은 {new Date(Date.now() + 7 * 86400000).toLocaleDateString("ko-KR")}이에요.</p>
          {error && <p className="help is-error" role="alert">{error}</p>}
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void createLink()}>링크 만들기</button>
          {newUrl && <div className="stack"><p className="help">링크를 가진 사람은 로그인 없이 7일 동안 볼 수 있어요. 언제든 공유를 해제할 수 있어요.</p><input className="input" readOnly value={newUrl} aria-label="공유 주소" onFocus={(e) => e.target.select()} /><div className="row"><button type="button" className="btn btn-outline" onClick={() => void copyLink()}>{copied ? "복사했어요" : "링크 복사"}</button>
            <button type="button" className="btn btn-outline" onClick={() => { if (typeof navigator.share === "function") void navigator.share({ title: diary.title, url: newUrl }).catch(() => undefined); else setError("이 브라우저에서는 링크를 복사해 공유해 주세요."); }}>다른 앱으로 공유</button></div></div>}
          {links.length > 0 && <div className="stack"><strong>사용 중인 공유 링크</strong>{links.map((link) => <div key={link.id} className="row between"><span className="small muted">{new Date(link.expires_at).toLocaleDateString("ko-KR")}까지</span><button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void revoke(link.id)}>공유 해제</button></div>)}</div>}
          <button type="button" className="btn btn-ghost" onClick={() => setSharing(false)}>닫기</button>
        </div>
      </Modal>}
    </>}
    {confirmDelete && <Modal label="다이어리 삭제" alert onClose={() => setConfirmDelete(false)}><h2>다이어리를 삭제할까요?</h2><p>다이어리와 사진 사본, 공유 링크가 삭제돼요. 사진첩 원본과 활동 기록은 남아요.</p>{error && <p role="alert">{error}</p>}<div className="row"><button className="btn btn-ghost" onClick={() => setConfirmDelete(false)}>취소</button><button className="btn btn-danger is-filled" disabled={busy} onClick={() => void remove()}>삭제하기</button></div></Modal>}
  </div>;
}
