"use client";

import Link from "next/link";
import { useState } from "react";
import { DocumentReview } from "../../../_components/DocumentReview";
import { Icon } from "../../../_components/Icon";
import { CatChip, Polaroid, Tag } from "../../../_components/ui";
import { ApiError, del, patch } from "../../../_lib/api";
import type { ActivityOut, Card, CardAction } from "../../../_lib/types";
import { fmtDate, type Category, type Photo } from "../../../_mock/data";
import { PhotoDetail } from "../../photos/_components/PhotoDetail";
import { CardStatus, Rows, type Row } from "./parts";

type Props = {
  card: Card;
  petId: string;
  /** Question buttons only work on the newest pending question. */
  active: boolean;
  photos: Record<string, Photo>;
  onAction: (actionId: string) => Promise<void>;
};

const TIME_LABEL = { morning: "아침", afternoon: "오후", evening: "저녁" } as const;

const str = (v: unknown) => (typeof v === "string" ? v : "");

/** One assistant card from the backend (saved / question / search_result / notice / failed ...). */
export function ChatCard({ card, petId, active, photos, onAction }: Props) {
  const ref = card.refs?.[0];
  if (card.kind === "draft" && ref?.type === "diary") return <div className="proposal">
    <div className="row between"><strong>{card.title}</strong><span className="badge">초안</span></div>
    {card.body && <p className="small">{card.body}</p>}
    <Link href={`/diary/${ref.id}`} className="btn btn-outline btn-sm">초안 확인하기</Link>
  </div>;
  if (card.kind === "range_confirm" && str(card.fields?.href).startsWith("/diary/new?")) return (
    <div className="proposal">
      <strong>{card.title}</strong>
      {card.body && <p className="small">{card.body}</p>}
      <Link href={str(card.fields?.href)} className="btn btn-outline btn-sm">범위 확인하기</Link>
    </div>
  );
  if (card.kind === "draft" && ref?.type === "medical_document") return <DocumentCard card={card} petId={petId} docId={ref.id} />;
  if (card.kind === "saved" && ref && (ref.type === "weight" || ref.type === "health_note" || ref.type === "schedule")) return <LinkCard card={card} to={ref.type === "schedule" ? `/calendar?date=${ref.date ?? ""}` : "/health"} />;
  if (card.kind === "saved" && card.refs?.some((r) => r.type === "photo") && !card.refs.some((r) => r.type === "activity")) return <SavedPhotoCard card={card} petId={petId} photos={photos} />;
  if (card.kind === "saved") return <SavedActivityCard card={card} petId={petId} photos={photos} />;
  if (card.kind === "question") return <QuestionCard card={card} active={active} onAction={onAction} />;
  if (card.kind === "search_result") return <SearchCard card={card} photos={photos} />;
  const danger = card.kind === "failed" || card.kind === "warning";
  if (card.kind === "answer" || card.kind === "warning") return <KnowledgeCard card={card} danger={danger} />;
  return (
    <div className={`notice${danger ? " is-danger" : ""}`} role={danger ? "alert" : "status"}>
      <Icon name={danger ? "alert" : "info"} />
      <div className="stack" style={{ gap: 4 }}>
        <strong>{card.title}</strong>
        {card.body && <span className="small">{card.body}</span>}
      </div>
    </div>
  );
}

/** Food / disease answer or intake warning: text from reviewed data, with sources and reference date. */
function KnowledgeCard({ card, danger }: { card: Card; danger: boolean }) {
  const reference = str(card.fields?.reference_date);
  const sources = card.sources ?? [];
  return (
    <div className={`notice${danger ? " is-danger" : ""}`} role={danger ? "alert" : "status"}>
      <Icon name={danger ? "alert" : "info"} />
      <div className="stack" style={{ gap: 6 }}>
        <strong>{card.title}</strong>
        {card.body && <span className="small" style={{ whiteSpace: "pre-line" }}>{card.body}</span>}
        {sources.length > 0 && (
          <div className="stack small muted" style={{ gap: 2 }}>
            {sources.map((src, i) => (
              <span key={i}>
                출처: {str(src.source_org)} · {str(src.title)}
                {src.is_sample === true ? " (시연용 샘플)" : ""}
              </span>
            ))}
            {reference && <span>자료 기준일: {reference}</span>}
          </div>
        )}
      </div>
    </div>
  );
}

function QuestionCard({ card, active, onAction }: Pick<Props, "card" | "active" | "onAction">) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const press = async (a: CardAction) => {
    setBusy(true);
    setError("");
    try {
      await onAction(a.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했어요. 다시 눌러 주세요.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="proposal" style={active ? undefined : { borderStyle: "solid", borderColor: "var(--color-border)" }}>
      <div className="row between">
        <strong>{card.title}</strong>
        {!active && <span className="badge">지난 질문</span>}
      </div>
      {card.body && <p className="small">{card.body}</p>}
      {active && (
        <div className="row">
          {(card.actions ?? []).map((a) => (
            <button
              key={a.id}
              type="button"
              className={`btn btn-sm ${a.kind === "cancel" ? "btn-ghost" : "btn-outline"}`}
              disabled={busy}
              onClick={() => void press(a)}
            >
              {a.label}
            </button>
          ))}
        </div>
      )}
      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function SavedPhotoCard({ card, petId, photos }: Pick<Props, "card" | "petId" | "photos">) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [updated, setUpdated] = useState<Record<string, Photo>>({});
  const [removed, setRemoved] = useState<string[]>([]);
  const refs = (card.refs ?? []).filter((ref) => ref.type === "photo" && !removed.includes(ref.id));
  const selected = selectedId ? updated[selectedId] ?? photos[selectedId] : null;

  return (
    <div className="proposal is-saved">
      <div className="row between"><strong>{card.title}</strong><CardStatus state="saved" /></div>
      {refs.length === 0 && <p className="help">저장된 사진이 없어요.</p>}
      {refs.map((ref) => {
        const photo = updated[ref.id] ?? photos[ref.id];
        return <div className="row between" key={ref.id}>
          <div><strong>{photo?.comment || "사진"}</strong>{photo && <div className="muted small">{fmtDate(photo.date, true)}</div>}</div>
          <div className="row">
            <Link href={`/photos?photo=${ref.id}`} className="btn btn-outline btn-sm">사진 보기</Link>
            <button className="btn btn-secondary btn-sm" type="button" disabled={!photo} onClick={() => setSelectedId(ref.id)}>수정</button>
          </div>
        </div>;
      })}
      {selected && <PhotoDetail
        photo={selected}
        petId={petId}
        initialView="edit"
        onClose={() => setSelectedId(null)}
        onChanged={(next) => setUpdated((current) => ({ ...current, [next.id]: next }))}
        onDeleted={() => { setRemoved((current) => [...current, selected.id]); setSelectedId(null); }}
      />}
    </div>
  );
}

function SavedActivityCard({ card, petId, photos }: Pick<Props, "card" | "petId" | "photos">) {
  const f = card.fields ?? {};
  const activityRef = card.refs?.find((r) => r.type === "activity");
  const photoRef = card.refs?.find((r) => r.type === "photo");
  const [state, setState] = useState<"saved" | "deleted">("saved");
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(str(f.title));
  const [date, setDate] = useState(str(f.occurred_on));
  const [shown, setShown] = useState({ title: str(f.title), date: str(f.occurred_on) });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const type = (str(f.type) || "other") as Category;
  const tags = Array.isArray(f.tags) ? (f.tags as string[]) : [];
  const time = str(f.time_of_day) as keyof typeof TIME_LABEL | "";
  const linked = card.refs?.filter((r) => r.type === "photo").map((r) => photos[r.id]).filter(Boolean) ?? [];

  const run = async (job: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await job();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  const rows: Row[] = [
    ["활동", <CatChip key="c" cat={type} label={shown.title} />],
    [
      "활동일",
      <span key="d" className="row" style={{ gap: 6 }}>
        {shown.date ? fmtDate(shown.date, true) : "-"}
        {str(f.date_source) === "posting_default" && <span className="badge">입력한 날 기본값</span>}
      </span>,
    ],
    ["시간대", time ? TIME_LABEL[time] : "미입력"],
  ];
  if (tags.length > 0)
    rows.push([
      "태그",
      <span key="t" className="row">
        {tags.map((t) => (
          <Tag key={t}>{t}</Tag>
        ))}
      </span>,
    ]);

  return (
    <div className={`proposal${state === "saved" ? " is-saved" : ""}`} style={state === "saved" ? undefined : { borderStyle: "solid", borderColor: "var(--color-border)" }}>
      <div className="row between">
        <strong>{card.title}</strong>
        <CardStatus state={state === "saved" ? "saved" : "deleted"} />
      </div>
      {state === "deleted" ? (
        <p className="help">활동 기록을 삭제했어요. 올린 사진은 사진첩에 그대로 있어요.</p>
      ) : editing ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (!activityRef) return;
            void run(async () => {
              const out = await patch<ActivityOut>(`/pets/${petId}/activities/${activityRef.id}`, { title: title.trim(), occurred_on: date });
              setShown({ title: out.title, date: out.occurred_on });
              setEditing(false);
            });
          }}
        >
          <div className="field">
            <label>제목</label>
            <input className="input" required maxLength={60} value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="field">
            <label>활동일</label>
            <input className="input" type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div className="row">
            <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>
              저장
            </button>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => setEditing(false)}>
              취소
            </button>
          </div>
        </form>
      ) : (
        <>
          <Rows rows={rows} />
          {card.body && linked.length > 0 && <p className="help">사진 {linked.length}장도 함께 저장했어요.</p>}
          <div className="row">
            {photoRef ? (
              <Link href={`/photos?photo=${photoRef.id}`} className="btn btn-outline btn-sm">
                사진 보기·수정
              </Link>
            ) : (
              shown.date && (
                <Link href={`/calendar?date=${shown.date}`} className="btn btn-outline btn-sm">
                  캘린더에서 보기
                </Link>
              )
            )}
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => setEditing(true)}>
              수정
            </button>
            <button
              className="btn btn-ghost btn-sm"
              type="button"
              disabled={busy}
              onClick={() => activityRef && void run(async () => {
                await del(`/pets/${petId}/activities/${activityRef.id}`);
                setState("deleted");
              })}
            >
              삭제
            </button>
          </div>
        </>
      )}
      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function SearchCard({ card, photos }: Pick<Props, "card" | "photos">) {
  const found = (card.refs ?? []).map((r) => photos[r.id]).filter(Boolean);
  const limited = card.fields?.limited === true;
  return (
    <div className="proposal" style={{ borderStyle: "solid", borderColor: "var(--color-border)" }}>
      <strong>{card.title}</strong>
      {card.body && <p className="small">{card.body}</p>}
      {found.length > 0 && (
        <div className="row" style={{ gap: "var(--space-3)", alignItems: "flex-start" }}>
          {found.slice(0, 12).map((p, i) => (
            <Link key={p.id} href={`/photos?photo=${p.id}`} style={{ width: 110, transform: `rotate(${i % 2 ? 2 : -3}deg)` }} aria-label="사진 보기">
              <Polaroid photo={p} caption={p.date.slice(5).replace("-", ".")} />
            </Link>
          ))}
        </div>
      )}
      {limited && <p className="help">결과가 많아 최근 사진 위주로 보여드려요. 조건을 더 알려 주세요.</p>}
      {found.length > 0 && (
        <div className="row">
          <Link href="/photos" className="btn btn-outline btn-sm">
            사진첩에서 보기
          </Link>
        </div>
      )}
    </div>
  );
}

/** Saved weight / health note / schedule: the text is already final, so only a link is shown. */
function LinkCard({ card, to }: { card: Card; to: string }) {
  const open = card.actions?.find((a) => a.kind === "open");
  return (
    <div className="proposal is-saved">
      <div className="row between">
        <strong>{card.title}</strong>
        <CardStatus state="saved" />
      </div>
      {card.body && <p className="small">{card.body}</p>}
      {open && (
        <Link href={to} className="btn btn-outline btn-sm" style={{ justifySelf: "start" }}>
          {open.label}
        </Link>
      )}
    </div>
  );
}

/** A medical document waiting for review: the review form opens right inside the chat. */
function DocumentCard({ card, petId, docId }: { card: Card; petId: string; docId: string }) {
  const [open, setOpen] = useState(false);
  if (open) return <DocumentReview petId={petId} docId={docId} />;
  return (
    <div className="proposal">
      <strong>{card.title}</strong>
      {card.body && <p className="small">{card.body}</p>}
      <button className="btn btn-primary btn-sm" type="button" style={{ justifySelf: "start" }} onClick={() => setOpen(true)}>
        {card.actions?.[0]?.label ?? "확인하러 가기"}
      </button>
    </div>
  );
}
