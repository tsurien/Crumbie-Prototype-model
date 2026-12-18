"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../_components/Icon";
import { usePetId } from "../../_components/MockState";
import { EmptyState, PageHeader, Polaroid } from "../../_components/ui";
import { ApiError, api, get, newKey } from "../../_lib/api";
import { toPhoto } from "../../_lib/photos";
import type { Page, PhotoOut } from "../../_lib/types";
import { firstParam, fmtDate, shortDate, type Photo, type SearchParams } from "../../_mock/data";
import { PhotoDetail } from "./_components/PhotoDetail";

export default function PhotosPage({ searchParams }: { searchParams: SearchParams }) {
  const initialId = firstParam(use(searchParams).photo);
  const petId = usePetId();
  const [items, setItems] = useState<Photo[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [openId, setOpenId] = useState<string | null>(initialId ?? null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(
    async (next: string | null) => {
      setError("");
      try {
        const page = await get<Page<PhotoOut>>(`/pets/${petId}/photos`, { limit: 60, cursor: next });
        setItems((xs) => (next ? [...xs, ...page.items.map(toPhoto)] : page.items.map(toPhoto)));
        setCursor(page.next_cursor);
      } catch (e) {
        setError(e instanceof ApiError ? e.message : "사진을 불러오지 못했어요.");
      } finally {
        setLoading(false);
      }
    },
    [petId],
  );

  useEffect(() => {
    void load(null);
  }, [load]);

  const upload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploading(true);
    setError("");
    try {
      const form = new FormData();
      for (const f of Array.from(files)) form.append("files", f);
      await api("POST", `/pets/${petId}/photos`, { form, idempotencyKey: newKey() });
      await load(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "사진을 올리지 못했어요.");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const open = items.find((p) => p.id === openId);
  const list = items;
  const byMonth = list.reduce<Record<string, Photo[]>>((acc, p) => {
    const k = `${p.date.slice(0, 4)}년 ${Number(p.date.slice(5, 7))}월`;
    (acc[k] ??= []).push(p);
    return acc;
  }, {});

  return (
    <>
      <PageHeader
        title="사진첩"
        desc="챗봇에 보낸 사진이 자동으로 모여요."
        actions={
          <>
            <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => void upload(e.target.files)} />
            <button type="button" className="btn btn-outline" disabled={uploading} onClick={() => fileRef.current?.click()}>
              <Icon name="camera" /> {uploading ? "올리는 중…" : "사진만 올리기"}
            </button>
            <Link href="/chat" className="btn btn-primary">
              <Icon name="chat" /> 챗봇으로 기록하며 올리기
            </Link>
          </>
        }
      />

      <p className="help" style={{ marginBottom: "var(--space-4)" }}>
        날짜, 한 줄 설명, 태그, 연결한 활동으로 찾아요. 사진 속 장면은 분석하지 않아요. 사진 찾기는{" "}
        <Link href="/chat" className="link">
          챗봇에서 “바다 사진 보여줘”처럼 말해
        </Link>{" "}
        보세요. 조건을 바꿔가며 이어서 찾을 수 있어요.
      </p>
      {error && (
        <div className="notice is-danger" role="alert" style={{ marginBottom: "var(--space-4)" }}>
          <Icon name="alert" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <p className="muted small" role="status">
          사진을 불러오는 중이에요…
        </p>
      ) : list.length === 0 ? (
        <EmptyState title="아직 사진이 없어요" desc="챗봇에 사진을 보내거나 ‘사진만 올리기’로 첫 사진을 올려 보세요." />
      ) : (
        <div className="stack-lg">
          {Object.entries(byMonth).map(([month, group]) => (
            <section key={month} className="stack" style={{ gap: "var(--space-2)" }}>
              <h2 className="row section-hand">
                {month} <span className="sticker">{group.length}장</span>
              </h2>
              <div className="photo-grid tilt">
                {group.map((p, i) => (
                  <button key={p.id} type="button" onClick={() => setOpenId(p.id)} aria-label={`${fmtDate(p.date)} 사진 상세`}>
                    <Polaroid photo={p} tape={i % 3 === 0} tapeIndex={i} caption={shortDate(p.date)} />
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {cursor && (
        <div style={{ textAlign: "center", marginTop: "var(--space-5)" }}>
          <button type="button" className="btn btn-outline" onClick={() => void load(cursor)}>
            더 보기
          </button>
        </div>
      )}

      {open && (
        <PhotoDetail
          key={open.id}
          photo={open}
          petId={petId}
          onClose={() => setOpenId(null)}
          onChanged={(next) => setItems((xs) => xs.map((x) => (x.id === next.id ? next : x)))}
          onDeleted={() => {
            setItems((xs) => xs.filter((x) => x.id !== open.id));
            setOpenId(null);
          }}
        />
      )}
    </>
  );
}
