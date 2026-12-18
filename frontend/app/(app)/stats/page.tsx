"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ColumnChart } from "../../_components/Charts";
import { Icon } from "../../_components/Icon";
import { usePetId } from "../../_components/MockState";
import { PageHeader } from "../../_components/ui";
import { ApiError, get } from "../../_lib/api";
import { fmtShort, parseIso, toIso, todayIso } from "../../_lib/dates";
import type { StatsOut, TrendPoint } from "../../_lib/types";
import { activityTypes, categories } from "../../_mock/data";

type Range = "week" | "month";

/** 기준일: offset 0 = 이번 주/이번 달, -1 = 지난주/지난달. 주는 월요일에 시작한다 (서버가 계산). */
function anchor(range: Range, offset: number): string {
  const t = parseIso(todayIso());
  return toIso(range === "month" ? new Date(t.getFullYear(), t.getMonth() + offset, 15) : new Date(t.getFullYear(), t.getMonth(), t.getDate() + offset * 7));
}

const label = (range: Range, st: StatsOut) => {
  if (range === "week") return `${fmtShort(st.range.start)} ~ ${fmtShort(st.range.end)}`;
  const d = parseIso(st.range.start);
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월`;
};

export default function StatsPage() {
  const petId = usePetId();
  const [range, setRange] = useState<Range>("week");
  const [offset, setOffset] = useState(0);
  const [st, setSt] = useState<StatsOut | null>(null);
  const [trendData, setTrendData] = useState<TrendPoint[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    Promise.all([
      get<StatsOut>(`/pets/${petId}/stats`, { period: range, date: anchor(range, offset) }),
      get<TrendPoint[]>(`/pets/${petId}/stats/trend`, { type: "walk", weeks: 5 }),
    ])
      .then(([s, t]) => {
        if (!live) return;
        setSt(s);
        setTrendData(t);
        setError("");
      })
      .catch((e) => live && setError(e instanceof ApiError ? e.message : "통계를 불러오지 못했어요."));
    return () => {
      live = false;
    };
  }, [petId, range, offset]);

  const hasRecord = st?.has_records ?? false;
  const counts = activityTypes.map((c) => ({ c, n: st?.counts[c] ?? 0 }));
  const max = Math.max(1, ...counts.map((x) => x.n));
  const trend = trendData.map((p) => ({ label: `${fmtShort(p.week_start)}~`, value: p.count }));
  const now = { label: st ? label(range, st) : "" };

  return (
    <>
      <PageHeader title="통계" desc="챗봇에 글이나 음성으로 남긴 산책·병원·미용 활동을 세요." />

      <div className="row between" style={{ marginBottom: "var(--space-4)" }}>
        <div className="seg" role="group" aria-label="기간">
          {(["week", "month"] as const).map((r) => (
            <button
              key={r}
              type="button"
              aria-pressed={range === r}
              onClick={() => {
                setRange(r);
                setOffset(0);
              }}
            >
              {r === "week" ? "주간" : "월간"}
            </button>
          ))}
        </div>
        <div className="row">
          <button className="icon-btn" type="button" aria-label="이전 기간" onClick={() => setOffset((o) => o - 1)}>
            <Icon name="left" />
          </button>
          <strong className="num" aria-live="polite">
            {now.label}
          </strong>
          <button className="icon-btn" type="button" aria-label="다음 기간" disabled={offset === 0} onClick={() => setOffset((o) => o + 1)}>
            <Icon name="right" />
          </button>
        </div>
      </div>

      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
      <div className="stack-lg">
        <section className="grid-3" aria-label="활동별 횟수 요약">
          {counts.map(({ c, n }) => (
            <div key={c} className="card kpi">
              <span className="muted small row" style={{ gap: 6 }}>
                <Icon name={categories[c].icon} size={16} style={{ color: categories[c].color }} />
                {categories[c].label}
              </span>
              {hasRecord ? (
                <span className="kpi-value">
                  {n}
                  <small>회</small>
                </span>
              ) : (
                <span className="kpi-value muted">기록 없음</span>
              )}
            </div>
          ))}
        </section>

        {/* 미기록과 0회를 구분한다 (FR-056) */}
        <div className="notice">
          <Icon name="info" />
          {hasRecord ? (
            <span>
              활동 기록이 없는 날이 <b className="num">{st?.days_without_records ?? 0}일</b> 있어요. 기록이 없는 날을 활동하지 않은 날로 보지 않아요.
            </span>
          ) : (
            <span>
              이 기간에는 남긴 활동 기록이 없어요. 0회가 아니라 기록 없음으로 표시해요. 빠진 활동은{" "}
              <Link href="/chat" className="link">
                챗봇
              </Link>
              에 알려주세요.
            </span>
          )}
        </div>

        <div className="grid-2">
          <section className="card">
            <div className="card-head">
              <h2>활동별 횟수</h2>
            </div>
            <div className="hbar" role="list">
              {counts.map(({ c, n }) => (
                <div key={c} className="hbar-row" role="listitem">
                  <span>{categories[c].label}</span>
                  <div className="hbar-track">
                    <div className="hbar-fill" style={{ width: `${(n / max) * 100}%`, background: categories[c].color }} />
                  </div>
                  <span className="num" style={{ textAlign: "right", fontWeight: 700 }}>
                    {hasRecord ? `${n}회` : <span className="muted tiny">기록 없음</span>}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>최근 5주 산책 횟수</h2>
            </div>
            <ColumnChart unit="회" color="var(--cat-walk)" data={trend} />
          </section>
        </div>

        <p className="help">진단서 업로드, 사진과 태그 수, 일정 완료 표시는 횟수에 들어가지 않아요.</p>
      </div>
    </>
  );
}
