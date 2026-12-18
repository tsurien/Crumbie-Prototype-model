"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { Icon } from "../../_components/Icon";
import { usePet, usePetId } from "../../_components/MockState";
import { PageHeader } from "../../_components/ui";
import { ApiError, get } from "../../_lib/api";
import { fmtDay, todayIso, toIso } from "../../_lib/dates";
import type { CalendarDay, CalendarOut } from "../../_lib/types";
import { categories, firstParam, type Category, type SearchParams } from "../../_mock/data";
import { DayDetail } from "./_components/DayDetail";

const catOf = (t: string): Category => (t === "walk" || t === "vet" || t === "grooming" || t === "health" ? t : "other");

export default function CalendarPage({ searchParams }: { searchParams: SearchParams }) {
  const params = use(searchParams);
  const date = firstParam(params.date);
  const TODAY = todayIso();
  const initialDate = date && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : TODAY;

  const pet = usePet();
  const petId = usePetId();
  const stopped = pet.status !== "living"; // 곁에 없으면 앞으로의 일정은 멈춘다 (FR-007)
  const [selected, setSelected] = useState(initialDate);
  const [ym, setYm] = useState(() => ({ y: Number(initialDate.slice(0, 4)), m: Number(initialDate.slice(5, 7)) - 1 }));
  const [days, setDays] = useState<Record<string, CalendarDay>>({});
  const [error, setError] = useState("");

  const month = `${ym.y}-${String(ym.m + 1).padStart(2, "0")}`;
  const load = useCallback(async () => {
    try {
      const out = await get<CalendarOut>(`/pets/${petId}/calendar`, { month });
      setDays(Object.fromEntries(out.days.map((d) => [d.date, d])));
      setError("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "캘린더를 불러오지 못했어요.");
    }
  }, [petId, month]);

  useEffect(() => {
    void load();
  }, [load]);

  const first = new Date(ym.y, ym.m, 1);
  const offset = first.getDay();
  const total = Math.ceil((offset + new Date(ym.y, ym.m + 1, 0).getDate()) / 7) * 7;
  const cells = Array.from({ length: total }, (_, i) => {
    const d = new Date(ym.y, ym.m, 1 - offset + i);
    return { date: toIso(d), day: d.getDate(), out: d.getMonth() !== ym.m };
  });
  const monthLabel = `${ym.y}년 ${ym.m + 1}월`;
  const dayOf = (iso: string) => {
    const d = days[iso];
    return { acts: d?.activities ?? [], plans: (d?.occurrences ?? []).filter((o) => !stopped || o.local_date < TODAY) };
  };

  const moveMonth = (by: number) => {
    const d = new Date(ym.y, ym.m + by, 1);
    setYm({ y: d.getFullYear(), m: d.getMonth() });
    setSelected(toIso(d));
  };

  return (
    <>
      <PageHeader
        title="캘린더"
        desc="지난 활동과 앞으로의 일정을 한눈에 봐요."
        actions={
          !stopped && (
            <Link href="/chat" className="btn btn-primary">
              <Icon name="plus" /> 챗봇으로 일정 등록
            </Link>
          )
        }
      />

      {stopped && (
        <div className="notice is-memorial" style={{ marginBottom: "var(--space-4)" }}>
          <Icon name="calendar" />
          <span>앞으로의 일정과 반복 알림은 멈췄어요. 지난 활동은 계속 볼 수 있어요.</span>
        </div>
      )}

      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
      <div className="row between" style={{ marginBottom: "var(--space-3)" }}>
        <div className="row">
          <button className="icon-btn" type="button" aria-label="이전 달" onClick={() => moveMonth(-1)}>
            <Icon name="left" />
          </button>
          <h2 className="num" aria-live="polite">
            {monthLabel}
          </h2>
          <button className="icon-btn" type="button" aria-label="다음 달" onClick={() => moveMonth(1)}>
            <Icon name="right" />
          </button>
        </div>
        <div className="legend" style={{ marginBottom: 0 }}>
          <span>
            <i style={{ background: "var(--color-text-muted)", borderRadius: "50%" }} /> 지난 활동
          </span>
          <span>
            <i style={{ boxShadow: "inset 0 0 0 2px var(--color-text-muted)", borderRadius: "50%" }} /> 일정
          </span>
          {(Object.keys(categories) as Category[]).map((c) => (
            <span key={c}>
              <i style={{ background: categories[c].color }} />
              {categories[c].label}
            </span>
          ))}
        </div>
      </div>

      <div className="grid-main">
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="cal" aria-label={monthLabel}>
            {"일월화수목금토".split("").map((w) => (
              <div key={w} className="cal-wd">
                {w}
              </div>
            ))}
            {cells.map((c) => {
              const { acts: done, plans: planned } = dayOf(c.date);
              const evs = [
                ...done.map((a) => ({ id: a.id, title: a.title, category: catOf(a.type), planned: false })),
                ...planned.map((s) => ({ id: s.id, title: s.title, category: catOf(s.type), planned: true })),
              ];
              return (
                <button
                  key={c.date}
                  type="button"
                  className={`cal-cell${c.out ? " is-out" : ""}${c.date === TODAY ? " is-today" : ""}${c.date === selected ? " is-selected" : ""}`}
                  onClick={() => setSelected(c.date)}
                  aria-pressed={c.date === selected}
                  aria-label={`${fmtDay(c.date)} 활동 ${done.length}건, 일정 ${planned.length}건`}
                >
                  <span className="cal-num num">{c.day}</span>
                  {evs.slice(0, 3).map((e) => (
                    <span key={e.id} className={`cal-ev${e.planned ? " is-planned" : ""}`} style={{ ["--c" as string]: categories[e.category].color }}>
                      <i />
                      <span>{e.title}</span>
                    </span>
                  ))}
                  {evs.length > 3 && <span className="tiny muted">+{evs.length - 3}</span>}
                  <span className="cal-dots">
                    {evs.map((e) => (
                      <i key={e.id} className={e.planned ? "is-planned" : ""} style={{ ["--c" as string]: categories[e.category].color }} />
                    ))}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <DayDetail
          key={selected}
          petId={petId}
          date={selected}
          focusId={selected === initialDate ? firstParam(params.item) : undefined}
          activities={dayOf(selected).acts}
          occurrences={dayOf(selected).plans}
          onChanged={load}
        />
      </div>
    </>
  );
}
