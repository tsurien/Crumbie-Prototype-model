"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { DocumentReview, uploadDocument } from "../../_components/DocumentReview";
import { LineChart } from "../../_components/Charts";
import { Icon } from "../../_components/Icon";
import { usePet, usePetId } from "../../_components/MockState";
import { Modal, PageHeader } from "../../_components/ui";
import { ApiError, del, get, newKey, patch, put } from "../../_lib/api";
import { fmtDay, fmtShort } from "../../_lib/dates";
import type { NoteKind, NoteOut, Page, VisitKind, VisitOut, WeightOut } from "../../_lib/types";
import { petLabel } from "../../_mock/data";
import { EditModal, type Field } from "./_components/EditModal";

const KIND_LABEL: Record<VisitKind, string> = { consultation: "진료", test: "검사", prescription: "처방", vaccination: "접종" };
const NOTE_LABEL: Record<NoteKind, string> = { symptom: "증상", medication: "투약", other: "기타" };
const SOURCE_LABEL = { chat: "챗봇 입력", manual: "직접 입력", document: "진단서 추출" } as const;
const kindBadge: Partial<Record<VisitKind, string>> = { test: "badge-info", vaccination: "badge-info" };

type Profile = { neutered: "yes" | "no" | null; allergies: string | null; conditions: string | null };
type Editing = { title: string; fields: Field[]; save: (v: Record<string, string>) => Promise<void> };
type Deleting = { what: string; note: string; run: () => Promise<void> };

/** Profile text value <-> select + free text. null = 미기록, "none" = 확인 후 없음. */
const profileText = (v: string | null) => (v === null ? "" : v === "none" ? "없음" : v);
const profileValue = (t: string): string | null => (t.trim() === "" ? null : t.trim() === "없음" ? "none" : t.trim());

export default function HealthPage() {
  const pet = usePet();
  const petId = usePetId();
  const [tab, setTab] = useState<"notes" | "visits">("notes");
  const [ws, setWs] = useState<WeightOut[]>([]);
  const [notes, setNotes] = useState<NoteOut[]>([]);
  const [visits, setVisits] = useState<VisitOut[]>([]);
  const [profile, setProfile] = useState<Profile>({ neutered: null, allergies: null, conditions: null });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [deleting, setDeleting] = useState<Deleting | null>(null);
  const [docId, setDocId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [pdfOpen, setPdfOpen] = useState(false);
  const [pdfFrom, setPdfFrom] = useState("");
  const [pdfTo, setPdfTo] = useState("");
  const [pdfToday, setPdfToday] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const base = `/pets/${petId}`;

  const reload = useCallback(async () => {
    try {
      const [w, n, v, p] = await Promise.all([
        get<Page<WeightOut>>(`${base}/weights`, { limit: 100 }),
        get<Page<NoteOut>>(`${base}/health-notes`, { limit: 100 }),
        get<Page<VisitOut>>(`${base}/medical-visits`, { limit: 100 }),
        get<Profile>(`${base}/health-profile`),
      ]);
      setWs(w.items);
      setNotes(n.items);
      setVisits(v.items);
      setProfile(p);
      setError("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "건강 기록을 불러오지 못했어요.");
    } finally {
      setLoading(false);
    }
  }, [base]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const sorted = [...ws].sort((a, b) => a.measured_on.localeCompare(b.measured_on));
  const last = sorted.at(-1);
  const prev = sorted.at(-2);
  const diff = last && prev ? Number(last.weight_kg) - Number(prev.weight_kg) : 0;
  const inPdfRange = (day: string) => Boolean(pdfFrom && pdfTo && day >= pdfFrom && day <= pdfTo);
  const pdfCounts = {
    weights: ws.filter((row) => inPdfRange(row.measured_on)).length,
    notes: notes.filter((row) => inPdfRange(row.noted_on)).length,
    visits: visits.filter((row) => inPdfRange(row.visited_on)).length,
  };
  const pdfRecordCount = pdfCounts.weights + pdfCounts.notes + pdfCounts.visits;
  const pdfRangeValid = Boolean(pdfFrom && pdfTo && pdfFrom <= pdfTo && pdfTo <= pdfToday);

  const openPdf = () => {
    const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(new Date());
    const start = new Date(`${today}T00:00:00Z`);
    start.setUTCDate(start.getUTCDate() - 89);
    setPdfToday(today);
    setPdfFrom(start.toISOString().slice(0, 10));
    setPdfTo(today);
    setError("");
    setPdfOpen(true);
  };

  const upload = async (file: File) => {
    setUploading(true);
    setError("");
    try {
      const doc = await uploadDocument(petId, file, newKey());
      setDocId(doc.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "문서를 올리지 못했어요.");
    } finally {
      setUploading(false);
    }
  };

  /** Fetch the PDF ourselves so the button can show progress; one click = one download. */
  const exportPdf = async () => {
    if (!pdfRangeValid || pdfRecordCount === 0) return;
    setExporting(true);
    setError("");
    try {
      const params = new URLSearchParams({ date_from: pdfFrom, date_to: pdfTo });
      const res = await fetch(`/api/v1${base}/health/export.pdf?${params.toString()}`, { credentials: "include" });
      if (!res.ok) throw new Error("export failed");
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = "health-record.pdf";
      a.click();
      URL.revokeObjectURL(url);
      setPdfOpen(false);
    } catch {
      setError("PDF를 만들지 못했어요. 잠시 뒤 다시 눌러 주세요.");
    } finally {
      setExporting(false);
    }
  };

  const saveProfile = async (next: Profile) => setProfile(await put<Profile>(`${base}/health-profile`, next));

  return (
    <>
      <PageHeader
        title="건강관리"
        desc={`${petLabel(pet)}의 몸무게, 건강 메모, 진료 이력을 관리해요.`}
        actions={
          <div className="row">
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void upload(f);
              }}
            />
            <button className="btn btn-outline" type="button" disabled={uploading} onClick={() => fileRef.current?.click()}>
              <Icon name="file" /> {uploading ? "올리는 중…" : "진단서 올리기"}
            </button>
            <button className="btn btn-outline" type="button" disabled={exporting} onClick={openPdf}>
              <Icon name="download" /> PDF로 내보내기
            </button>
            <Link href="/chat" className="btn btn-primary">
              <Icon name="chat" /> 챗봇으로 기록
            </Link>
          </div>
        }
      />

      <div className="stack-lg">
        {error && (
          <p className="help is-error" role="alert">
            {error}
          </p>
        )}
        {docId && (
          <section className="card">
            <DocumentReview
              petId={petId}
              docId={docId}
              onChange={(d) => {
                if (d.status === "approved") void reload();
              }}
            />
            <button className="btn btn-ghost btn-sm" type="button" style={{ marginTop: "var(--space-2)" }} onClick={() => setDocId(null)}>
              닫기
            </button>
          </section>
        )}
        {loading && <p className="muted small">불러오는 중이에요…</p>}
        {/* 몸무게: 건강관리의 측정 항목은 몸무게만 있다 (FR-039, FR-040) */}
        <section className="card">
          <div className="card-head">
            <h2>몸무게 변화</h2>
            {last && (
              <span className="muted small num">
                최근 {fmtDay(last.measured_on)} <b style={{ color: "var(--color-text)" }}>{Number(last.weight_kg)}kg</b>
                {prev && ` · 지난 측정보다 ${diff >= 0 ? "▲" : "▼"} ${Math.abs(diff).toFixed(1)}kg`}
              </span>
            )}
          </div>
          {sorted.length > 1 ? (
            <LineChart unit="kg" series={[{ name: "몸무게", color: "var(--pet-1)", points: sorted.map((w) => ({ x: fmtShort(w.measured_on), y: Number(w.weight_kg) })) }]} />
          ) : (
            <p className="muted small">몸무게를 두 번 이상 기록하면 그래프를 보여드려요. 챗봇에 “오늘 몸무게 4.2kg”처럼 알려주세요.</p>
          )}
          {sorted.length > 0 && (
            <div className="table-wrap" style={{ marginTop: "var(--space-4)" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>측정일</th>
                    <th>몸무게</th>
                    <th>입력 출처</th>
                    <th>
                      <span className="sr-only">관리</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {[...sorted].reverse().map((w) => (
                    <tr key={w.id}>
                      <td>{fmtDay(w.measured_on, true)}</td>
                      <td className="num">{Number(w.weight_kg).toFixed(2).replace(/\.?0+$/, "")} kg</td>
                      <td className="muted small">{SOURCE_LABEL[w.source]}</td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          className="btn btn-ghost btn-sm"
                          type="button"
                          aria-label={`${fmtDay(w.measured_on)} 몸무게 수정`}
                          onClick={() =>
                            setEditing({
                              title: "몸무게 수정",
                              fields: [
                                { name: "date", label: "측정일", type: "date", value: w.measured_on, required: true },
                                { name: "kg", label: "몸무게 (kg)", type: "number", value: String(Number(w.weight_kg)), required: true },
                              ],
                              save: async (v) => {
                                await patch(`${base}/weights/${w.id}`, { measured_on: v.date, weight_kg: v.kg });
                                await reload();
                              },
                            })
                          }
                        >
                          수정
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          type="button"
                          aria-label={`${fmtDay(w.measured_on)} 몸무게 삭제`}
                          onClick={() =>
                            setDeleting({
                              what: `${fmtDay(w.measured_on)} 몸무게 ${Number(w.weight_kg)}kg`,
                              note: "그래프에서도 사라져요.",
                              run: async () => {
                                await del(`${base}/weights/${w.id}`);
                                await reload();
                              },
                            })
                          }
                        >
                          삭제
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* 건강 프로필: 미기록은 "없음"과 구분 (FR-038) */}
        <section className="card">
          <div className="card-head">
            <h2>건강 프로필</h2>
            <button
              className="btn btn-ghost btn-sm"
              type="button"
              onClick={() =>
                setEditing({
                  title: "건강 프로필 수정",
                  fields: [
                    { name: "neutered", label: "중성화", type: "text", value: profile.neutered === "yes" ? "함" : profile.neutered === "no" ? "안 함" : "", help: "“함” 또는 “안 함”을 적어주세요. 비워두면 미기록으로 표시해요." },
                    { name: "allergies", label: "알레르기", type: "text", value: profileText(profile.allergies), help: "확인했는데 없다면 “없음”이라고 적어주세요. 비워두면 미기록으로 표시해요." },
                    { name: "conditions", label: "기존 질환", type: "text", value: profileText(profile.conditions), help: "확인했는데 없다면 “없음”이라고 적어주세요." },
                  ],
                  save: async (v) => {
                    const n = v.neutered.trim();
                    if (n !== "" && n !== "함" && n !== "안 함") throw new Error("중성화는 “함” 또는 “안 함”으로 적어주세요.");
                    await saveProfile({ neutered: n === "함" ? "yes" : n === "안 함" ? "no" : null, allergies: profileValue(v.allergies), conditions: profileValue(v.conditions) });
                  },
                })
              }
            >
              <Icon name="pencil" size={16} /> 수정
            </button>
          </div>
          <div className="grid-3">
            {(
              [
                ["중성화", profile.neutered === "yes" ? "중성화 완료" : profile.neutered === "no" ? "중성화 안 함" : ""],
                ["알레르기", profileText(profile.allergies)],
                ["기존 질환", profileText(profile.conditions)],
              ] as const
            ).map(([k, v]) => (
              <div key={k} className="stack" style={{ gap: 2 }}>
                <span className="muted small">{k}</span>
                {v ? (
                  <strong>{v}</strong>
                ) : (
                  <span className="badge" style={{ justifySelf: "start" }}>
                    미기록
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* 건강 메모 (FR-042) / 진료 이력 (FR-041) */}
        <section className="card">
          <div className="seg" role="group" aria-label="기록 종류" style={{ marginBottom: "var(--space-3)" }}>
            <button type="button" aria-pressed={tab === "notes"} onClick={() => setTab("notes")}>
              건강 메모
            </button>
            <button type="button" aria-pressed={tab === "visits"} onClick={() => setTab("visits")}>
              진료 이력
            </button>
          </div>

          {tab === "notes" ? (
            <>
              <p className="help">챗봇에 말한 증상과 투약 내용이 자동으로 저장돼요. 병원 방문 횟수에는 들어가지 않아요.</p>
              <ul className="list">
                {notes.map((n) => {
                  const visit = visits.find((v) => v.id === n.medical_visit_id);
                  return (
                    <li key={n.id} className="list-row" style={{ alignItems: "flex-start" }}>
                      <div className="grow stack" style={{ gap: 4 }}>
                        <div className="row">
                          <span className="badge">{NOTE_LABEL[n.kind]}</span>
                          <span className="muted small">{fmtDay(n.noted_on, true)}</span>
                        </div>
                        <p>{n.text}</p>
                        {visit && (
                          <span className="small muted">
                            <Icon name="link" size={12} /> {fmtDay(visit.visited_on)} {visit.hospital_name} 진료와 연결됨
                          </span>
                        )}
                      </div>
                      <div className="row" style={{ flexWrap: "nowrap", gap: 0 }}>
                        <button
                          className="icon-btn"
                          type="button"
                          aria-label={`${fmtDay(n.noted_on)} 건강 메모 수정`}
                          onClick={() =>
                            setEditing({
                              title: "건강 메모 수정",
                              fields: [
                                { name: "date", label: "날짜", type: "date", value: n.noted_on, required: true },
                                { name: "text", label: "내용", type: "text", value: n.text, required: true },
                              ],
                              save: async (v) => {
                                await patch(`${base}/health-notes/${n.id}`, { noted_on: v.date, text: v.text });
                                await reload();
                              },
                            })
                          }
                        >
                          <Icon name="pencil" size={16} />
                        </button>
                        <button
                          className="icon-btn"
                          type="button"
                          aria-label={`${fmtDay(n.noted_on)} 건강 메모 삭제`}
                          onClick={() =>
                            setDeleting({
                              what: `${fmtDay(n.noted_on)} 건강 메모`,
                              note: "연결된 진료 이력은 그대로 남아요.",
                              run: async () => {
                                await del(`${base}/health-notes/${n.id}`);
                                await reload();
                              },
                            })
                          }
                        >
                          <Icon name="trash" size={16} />
                        </button>
                      </div>
                    </li>
                  );
                })}
                {notes.length === 0 && <li className="muted small">건강 메모가 없어요. 챗봇에 “오늘 기침했어”처럼 알려주세요.</li>}
              </ul>
            </>
          ) : (
            <>
              <p className="help">진단서·검사결과지·처방전에서 읽고 보호자가 승인한 내용이에요. 통계의 병원 방문 횟수에는 들어가지 않아요.</p>
              <ul className="list">
                {visits.map((r) => (
                  <li key={r.id} className="list-row" style={{ alignItems: "flex-start" }}>
                    <span className="date-box">
                      <span className="tiny">{Number(r.visited_on.slice(5, 7))}월</span>
                      <b className="num">{Number(r.visited_on.slice(8))}</b>
                    </span>
                    <div className="grow stack" style={{ gap: 4 }}>
                      <div className="row">
                        <span className={`badge ${kindBadge[r.kind] ?? ""}`}>{KIND_LABEL[r.kind]}</span>
                        <strong>{r.summary}</strong>
                      </div>
                      <span className="muted small">
                        {r.hospital_name || "병원 이름 없음"} · {r.visited_on.slice(0, 4)}년
                      </span>
                      <ul className="small" style={{ paddingLeft: "var(--space-4)", listStyle: "disc" }}>
                        {r.items.map((it, i) => (
                          <li key={`${it.name}-${i}`}>{[it.name, it.value, it.note].filter(Boolean).join(" · ")}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="row" style={{ flexWrap: "nowrap", gap: 0 }}>
                      <button
                        className="icon-btn"
                        type="button"
                        aria-label={`${fmtDay(r.visited_on)} 진료 이력 수정`}
                        onClick={() =>
                          setEditing({
                            title: "진료 이력 수정",
                            fields: [
                              { name: "date", label: "진료일", type: "date", value: r.visited_on, required: true },
                              { name: "hospital", label: "병원", type: "text", value: r.hospital_name },
                              { name: "summary", label: "진료 내용", type: "text", value: r.summary },
                            ],
                            save: async (v) => {
                              await patch(`${base}/medical-visits/${r.id}`, { visited_on: v.date, hospital_name: v.hospital, summary: v.summary });
                              await reload();
                            },
                          })
                        }
                      >
                        <Icon name="pencil" size={16} />
                      </button>
                      <button
                        className="icon-btn"
                        type="button"
                        aria-label={`${fmtDay(r.visited_on)} 진료 이력 삭제`}
                        onClick={() =>
                          setDeleting({
                            what: `${fmtDay(r.visited_on)} ${r.hospital_name} 진료 이력`,
                            note: "이 진료와 연결된 건강 메모는 남고 연결만 풀려요.",
                            run: async () => {
                              await del(`${base}/medical-visits/${r.id}`);
                              await reload();
                            },
                          })
                        }
                      >
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  </li>
                ))}
                {visits.length === 0 && <li className="muted small">진료 이력이 없어요. 챗봇에 진단서 사진을 올려주세요.</li>}
              </ul>
            </>
          )}
        </section>

        <div className="notice">
          <Icon name="shield" />
          <span>
            진단서 원본은 보관하지 않아요. 필요한 진료 항목만 저장하고 원본과 임시 파일은 바로 폐기해요. 크럼비는 질병 진단, 정상·이상 판정, 치료·투약량 추천을 하지
            않아요.
          </span>
        </div>
      </div>

      {pdfOpen && (
        <Modal label="건강기록 PDF" onClose={() => setPdfOpen(false)}>
          <div className="stack">
            <h2>건강기록 PDF</h2>
            <label className="field">시작일
              <input className="input" type="date" required max={pdfToday} value={pdfFrom} onChange={(e) => setPdfFrom(e.target.value)} />
            </label>
            <label className="field">종료일
              <input className="input" type="date" required max={pdfToday} value={pdfTo} onChange={(e) => setPdfTo(e.target.value)} />
            </label>
            {!pdfRangeValid && pdfFrom && pdfTo && <p className="help is-error" role="alert">오늘까지의 날짜로, 시작일이 종료일보다 늦지 않게 선택해 주세요.</p>}
            <div className="card stack" style={{ background: "var(--color-surface-muted)" }}>
              <strong>PDF에 담길 내용</strong>
              <span>{pdfCounts.visits}건 진료 이력 · {pdfCounts.weights}건 몸무게 · {pdfCounts.notes}건 건강 메모</span>
              <span className="small muted">몸무게 기록이 2건 이상이면 변화 그래프를 넣어요.</span>
            </div>
            {pdfRangeValid && pdfRecordCount === 0 && <p className="notice">이 기간에는 건강 기록이 없어요. 날짜 범위를 바꿔 주세요.</p>}
            <p className="help">저장된 기록만 담고 진단서 원본은 포함하지 않아요. 건강 정보가 담긴 파일을 보낼 곳을 확인해 주세요.</p>
            {error && <p className="help is-error" role="alert">{error}</p>}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn btn-ghost" type="button" onClick={() => setPdfOpen(false)}>취소</button>
              <button className="btn btn-primary" type="button" disabled={!pdfRangeValid || pdfRecordCount === 0 || exporting} onClick={() => void exportPdf()}>
                {exporting ? "만드는 중…" : "PDF 만들기"}
              </button>
            </div>
          </div>
        </Modal>
      )}
      {editing && <EditModal title={editing.title} fields={editing.fields} onSave={editing.save} onClose={() => setEditing(null)} />}
      {deleting && (
        <Modal label="건강 기록 삭제" alert onClose={() => setDeleting(null)}>
          <h2>이 기록을 삭제할까요?</h2>
          <p className="muted">
            {deleting.what}을 삭제해요. {deleting.note}
          </p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={() => setDeleting(null)}>
              취소
            </button>
            <button
              className="btn btn-danger is-filled"
              type="button"
              onClick={() => {
                deleting
                  .run()
                  .catch((e) => setError(e instanceof ApiError ? e.message : "삭제하지 못했어요."))
                  .finally(() => setDeleting(null));
              }}
            >
              삭제하기
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
