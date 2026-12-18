"use client";

import { useState } from "react";
import { Icon } from "../../../_components/Icon";
import { CatChip, Modal } from "../../../_components/ui";
import { ApiError, del, patch, put } from "../../../_lib/api";
import { fmtDay, fmtTime, kstInstant, timeValue, todayIso } from "../../../_lib/dates";
import type { CalendarActivity, OccurrenceOut, OccurrenceStatus } from "../../../_lib/types";
import type { Category } from "../../../_mock/data";

const statusText: Record<OccurrenceStatus, string> = { planned: "예정", done: "완료", skipped: "건너뜀" };
const SLOT_LABEL: Record<string, string> = { morning: "아침", afternoon: "오후", evening: "저녁" };
const catOf = (t: string): Category => (t === "walk" || t === "vet" || t === "grooming" || t === "health" ? t : "other");

type Target = { kind: "activity"; item: CalendarActivity } | { kind: "schedule"; item: OccurrenceOut };

/** 선택한 날짜의 활동·일정 상세. 일정 완료는 활동을 새로 만들지 않는다 (FR-054) */
export function DayDetail({
  petId,
  date,
  focusId,
  activities,
  occurrences,
  onChanged,
}: {
  petId: string;
  date: string;
  focusId?: string;
  activities: CalendarActivity[];
  occurrences: OccurrenceOut[];
  onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<Target | null>(null);
  const [deleting, setDeleting] = useState<Target | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const base = `/pets/${petId}`;

  const run = async (job: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await job();
      await onChanged();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했어요. 다시 시도해 주세요.");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const setStatus = (o: OccurrenceOut, status: OccurrenceStatus) => run(() => put(`${base}/occurrences/${o.id}/status`, { status }));

  const tools = (target: Target) => (
    <div className="row" style={{ flexWrap: "nowrap", gap: 0 }}>
      <button className="icon-btn" type="button" aria-label={`${target.item.title} 수정`} onClick={() => setEditing(target)}>
        <Icon name="pencil" size={16} />
      </button>
      <button className="icon-btn" type="button" aria-label={`${target.item.title} 삭제`} onClick={() => setDeleting(target)}>
        <Icon name="trash" size={16} />
      </button>
    </div>
  );

  return (
    <section className="card">
      <div className="card-head">
        <h2>{fmtDay(date)}</h2>
        {date === todayIso() && <span className="badge">오늘</span>}
      </div>

      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
      {activities.length + occurrences.length === 0 && <p className="muted small">이 날은 기록이나 일정이 없어요.</p>}

      <ul className="list">
        {activities.map((a) => (
          <li key={a.id} className={`list-row${a.id === focusId ? " is-selected" : ""}`} style={{ alignItems: "flex-start" }}>
            <CatChip cat={catOf(a.type)} />
            <div className="grow stack" style={{ gap: 4 }}>
              <strong>{a.title}</strong>
              <span className="muted small">지난 활동 · {a.time_of_day ? SLOT_LABEL[a.time_of_day] : "시간대 미입력"}</span>
            </div>
            {tools({ kind: "activity", item: a })}
          </li>
        ))}
        {occurrences.map((o) => {
          const linked = activities.find((a) => a.id === o.activity_id);
          const candidates = activities.filter((a) => a.type === o.type);
          return (
            <li key={o.id} className={`list-row${o.id === focusId ? " is-selected" : ""}`} style={{ alignItems: "flex-start" }}>
              <CatChip cat={catOf(o.type)} dashed />
              <div className="grow stack" style={{ gap: 6 }}>
                <strong>{o.title}</strong>
                <span className="muted small num">
                  일정 · {o.all_day ? "시간 미정" : fmtTime(o.starts_at)} · {statusText[o.status]}
                  {o.repeat_text && ` · ${o.repeat_text}`}
                </span>
                {o.status === "done" &&
                  (linked ? (
                    <span className="small row">
                      <Icon name="link" size={14} /> {linked.title} 활동과 연결됨
                      <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void run(() => del(`${base}/occurrences/${o.id}/activity`))}>
                        연결 해제
                      </button>
                    </span>
                  ) : candidates.length > 0 ? (
                    candidates.map((a) => (
                      <button
                        key={a.id}
                        className="btn btn-outline btn-sm"
                        type="button"
                        disabled={busy}
                        style={{ justifySelf: "start" }}
                        onClick={() => void run(() => put(`${base}/occurrences/${o.id}/activity`, { activity_id: a.id }))}
                      >
                        <Icon name="link" size={14} /> {a.title} 활동에 연결
                      </button>
                    ))
                  ) : (
                    <span className="help">완료로 표시해도 활동은 생기지 않아요. 다녀온 활동은 챗봇에 글로 남겨주세요.</span>
                  ))}
                <div className="row">
                  {o.status === "planned" ? (
                    <>
                      <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void setStatus(o, "done")}>
                        <Icon name="check" size={16} /> 완료로 표시
                      </button>
                      <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void setStatus(o, "skipped")}>
                        건너뛰기
                      </button>
                    </>
                  ) : (
                    <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void setStatus(o, "planned")}>
                      예정으로 되돌리기
                    </button>
                  )}
                </div>
              </div>
              {tools({ kind: "schedule", item: o })}
            </li>
          );
        })}
      </ul>

      <p className="help" style={{ marginTop: "var(--space-3)" }}>
        일정 완료는 통계 횟수에 들어가지 않아요. 반복 일정은 회차마다 따로 표시해요.
      </p>

      {editing && (
        <EditDialog
          target={editing}
          date={date}
          onClose={() => setEditing(null)}
          onSave={async (values) => {
            const t = editing;
            const ok = await run(() =>
              t.kind === "activity"
                ? patch(`${base}/activities/${t.item.id}`, { title: values.title, occurred_on: values.date, time_of_day: values.extra || null })
                : patch(`${base}/occurrences/${t.item.id}`, {
                    scope: values.scope,
                    title: values.title,
                    starts_at: kstInstant(values.date, values.extra),
                  }),
            );
            if (ok) setEditing(null);
          }}
        />
      )}

      {deleting && (
        <Modal label="삭제 확인" alert onClose={() => setDeleting(null)}>
          <h2>{deleting.kind === "activity" ? "활동을 삭제할까요?" : "일정을 삭제할까요?"}</h2>
          <p className="muted">
            {deleting.kind === "activity"
              ? `${deleting.item.title} 기록이 캘린더와 통계에서 사라져요. 저장한 다이어리와 사진은 그대로 남아요.`
              : deleting.item.repeat_text
                ? `${deleting.item.title} 반복 일정 전체가 사라져요. 한 번만 빼려면 “건너뛰기”를 눌러 주세요. 연결한 활동은 그대로 남아요.`
                : `${deleting.item.title} 일정이 사라져요. 연결한 활동은 그대로 남아요.`}
          </p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={() => setDeleting(null)}>
              취소
            </button>
            <button
              className="btn btn-danger is-filled"
              type="button"
              disabled={busy}
              onClick={() => {
                const d = deleting;
                void run(() => del(d.kind === "activity" ? `${base}/activities/${d.item.id}` : `${base}/schedules/${d.item.schedule_id}`)).then((ok) => ok && setDeleting(null));
              }}
            >
              삭제하기
            </button>
          </div>
        </Modal>
      )}
    </section>
  );
}

function EditDialog({
  target,
  date,
  onClose,
  onSave,
}: {
  target: Target;
  date: string;
  onClose: () => void;
  onSave: (v: { title: string; date: string; extra: string; scope: "this" | "this_and_following" }) => Promise<void>;
}) {
  const isActivity = target.kind === "activity";
  const repeats = target.kind === "schedule" && !!target.item.repeat_text;
  const [scope, setScope] = useState<"this" | "this_and_following">("this");
  return (
    <Modal label="수정" onClose={onClose}>
      <h2>{isActivity ? "활동 수정" : "일정 수정"}</h2>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void onSave({ title: String(f.get("title")).trim(), date: String(f.get("date")), extra: String(f.get("extra") ?? ""), scope });
        }}
      >
        <div className="field">
          <label htmlFor="ev-title">제목</label>
          <input id="ev-title" name="title" className="input" required maxLength={100} defaultValue={target.item.title} />
        </div>
        <div className="field">
          <label htmlFor="ev-date">날짜</label>
          <input id="ev-date" name="date" type="date" className="input" required defaultValue={date} />
        </div>
        <div className="field">
          {target.kind === "activity" ? (
            <>
              <label htmlFor="ev-extra">시간대</label>
              <select id="ev-extra" name="extra" className="input" defaultValue={target.item.time_of_day ?? ""}>
                <option value="">미입력</option>
                {Object.entries(SLOT_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </>
          ) : (
            <>
              <label htmlFor="ev-extra">시간</label>
              <input id="ev-extra" name="extra" type="time" className="input" defaultValue={target.item.all_day ? "" : timeValue(target.item.starts_at)} />
            </>
          )}
        </div>
        {repeats && (
          <fieldset className="stack" style={{ gap: 4, border: 0, padding: 0 }}>
            <legend className="small muted">어디까지 바꿀까요?</legend>
            <label className="row small" style={{ gap: 6 }}>
              <input type="radio" name="scope" checked={scope === "this"} onChange={() => setScope("this")} /> 이번 회차만
            </label>
            <label className="row small" style={{ gap: 6 }}>
              <input type="radio" name="scope" checked={scope === "this_and_following"} onChange={() => setScope("this_and_following")} /> 이번 회차와 이후 모두
            </label>
          </fieldset>
        )}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn btn-ghost" type="button" onClick={onClose}>
            취소
          </button>
          <button className="btn btn-primary" type="submit">
            저장하기
          </button>
        </div>
      </form>
    </Modal>
  );
}
