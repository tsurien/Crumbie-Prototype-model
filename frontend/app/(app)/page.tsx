"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { usePet, usePetId } from "../_components/MockState";
import { Icon } from "../_components/Icon";
import { CatChip, Mascot, PetAvatar, Polaroid, Tape } from "../_components/ui";
import { get } from "../_lib/api";
import { fmtDay, fmtShort, fmtTime, parseIso, todayIso } from "../_lib/dates";
import { toPhoto } from "../_lib/photos";
import type { ActivityOut, CalendarOut, DiarySummary, OccurrenceOut, Page, PhotoOut } from "../_lib/types";
import { ageText, petLabel, photoHref, shortDate, speciesLabel, statusLabel, type Category, type Photo } from "../_mock/data";

const catOf = (t: string): Category => (t === "walk" || t === "vet" || t === "grooming" || t === "health" ? t : "other");
const dday = (date: string, today: string) => Math.round((parseIso(date).getTime() - parseIso(today).getTime()) / 86_400_000);
const nextMonth = (today: string) => {
  const d = parseIso(today);
  const n = new Date(d.getFullYear(), d.getMonth() + 1, 1);
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}`;
};

export default function HomePage() {
  const pet = usePet();
  const petId = usePetId();
  const memorial = pet.status !== "living";
  const TODAY = todayIso();
  const [recentPhotos, setRecentPhotos] = useState<Photo[]>([]);
  const [recent, setRecent] = useState<ActivityOut[]>([]);
  const [recentDiaries, setRecentDiaries] = useState<DiarySummary[]>([]);
  const [upcoming, setUpcoming] = useState<OccurrenceOut[]>([]);

  useEffect(() => {
    let live = true;
    const month = TODAY.slice(0, 7);
    // Each block loads on its own so one failure does not blank the whole home screen.
    get<Page<PhotoOut>>(`/pets/${petId}/photos`, { limit: 4 })
      .then((p) => live && setRecentPhotos(p.items.map(toPhoto)))
      .catch(() => undefined);
    get<Page<ActivityOut>>(`/pets/${petId}/activities`, { limit: 4 })
      .then((p) => live && setRecent(p.items))
      .catch(() => undefined);
    get<Page<DiarySummary>>(`/pets/${petId}/diaries`, { limit: 2 })
      .then((p) => live && setRecentDiaries(p.items))
      .catch(() => undefined);
    if (!memorial)
      Promise.all([get<CalendarOut>(`/pets/${petId}/calendar`, { month }), get<CalendarOut>(`/pets/${petId}/calendar`, { month: nextMonth(TODAY) })])
        .then(([a, b]) => {
          if (!live) return;
          const all = [...a.days, ...b.days].flatMap((d) => d.occurrences).filter((o) => o.status === "planned" && o.local_date >= TODAY);
          setUpcoming(all.sort((x, y) => x.starts_at.localeCompare(y.starts_at)).slice(0, 3));
        })
        .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [petId, memorial, TODAY]);

  return (
    <div className="stack-lg">
      <header>
        <p className="muted small">{fmtDay(TODAY, true)}</p>
        <h1>안녕하세요, 보호자님</h1>
      </header>

      {/* 프로필 + 챗봇 진입 */}
      <section className={`card card-lg is-raised has-tape${memorial ? " is-memorial-card" : ""}`}>
        <Tape pos="corner-tr" index={1} />
        <div className="row" style={{ gap: "var(--space-4)", flexWrap: "nowrap", alignItems: "flex-start" }}>
          <div className="profile-polaroid">
            {recentPhotos[0] ? <Polaroid photo={recentPhotos[0]} caption={petLabel(pet)} /> : <PetAvatar pet={pet} size={72} />}
          </div>
          <div className="stack" style={{ gap: 4, justifyItems: "start" }}>
            <h2 className="section-hand" style={{ fontSize: "1.75rem" }}>
              {petLabel(pet)}
            </h2>
            <p className="muted small">
              {speciesLabel[pet.species]} · {ageText(pet)}
            </p>
            <span className={`badge ${memorial ? "badge-memorial" : "badge-saved"}`}>{statusLabel[pet.status]}</span>
          </div>
        </div>
        <Link
          href="/chat"
          className="composer-box"
          style={{ marginTop: "var(--space-5)", alignItems: "center", paddingLeft: "var(--space-4)" }}
        >
          <Mascot size={28} />
          <span className="muted" style={{ flex: 1 }}>
            {memorial
              ? `${petLabel(pet)}의 추억 사진을 찾거나 다이어리를 만들어보세요`
              : `오늘 ${pet.name}의 하루를 사진이나 한 줄로 알려주세요`}
          </span>
          <span className="send-btn" aria-hidden="true">
            <Icon name="chat" />
          </span>
        </Link>
        <div className="chip-row" style={{ marginTop: "var(--space-3)" }}>
          {(memorial
            ? ["📖 다이어리 만들기", "🔎 사진 찾기"]
            : ["📷 사진 올리기", "🐾 활동 기록", "⚖️ 건강 기록", "🗓️ 일정 등록", "📖 다이어리 만들기"]
          ).map((label) => (
            <Link key={label} href="/chat" className="chip">
              {label}
            </Link>
          ))}
        </div>
      </section>

      {memorial && (
        <div className="notice is-memorial">
          <Icon name="book" />
          <span>
            {petLabel(pet)}의 사진·다이어리·건강 기록은 모두 보관되어 있어요. 앞으로의 일정과 알림은 멈췄고, 지난 기록 보기와 추억 다이어리 만들기는 계속할 수
            있어요.
          </span>
        </div>
      )}

      <div className="grid-main">
        <div className="stack">
          <section className="card">
            <div className="card-head">
              <h2>최근 사진</h2>
              <Link href="/photos" className="link-more">
                사진첩 <Icon name="right" size={16} />
              </Link>
            </div>
            <div className="tilt" style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0,1fr))", gap: "var(--space-4)", padding: "var(--space-2) var(--space-1)" }}>
              {recentPhotos.map((p) => (
                <Link key={p.id} href={photoHref(p.id)} aria-label={`${fmtDay(p.date)} 사진 상세 보기`}>
                  <Polaroid photo={p} caption={shortDate(p.date)} />
                </Link>
              ))}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>최근 활동</h2>
              <Link href="/calendar" className="link-more">
                캘린더 <Icon name="right" size={16} />
              </Link>
            </div>
            <ul className="list">
              {recent.length === 0 && <li className="muted small">아직 남긴 활동이 없어요. 챗봇에 오늘 있었던 일을 알려주세요.</li>}
              {recent.map((a) => (
                <li key={a.id}>
                  <Link href={`/calendar?date=${a.occurred_on}&item=${a.id}`} className="list-row">
                    <CatChip cat={catOf(a.type)} />
                    <span className="grow ellipsis">{a.title}</span>
                    <span className="muted small num">{fmtShort(a.occurred_on)}</span>
                    <Icon name="right" size={16} className="muted" />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>

        <div className="stack">
          <section className="card">
            <div className="card-head">
              <h2>다가오는 일정</h2>
            </div>
            {memorial ? (
              <p className="muted small">앞으로의 일정은 멈춰 있어요.</p>
            ) : (
              <ul className="list">
                {upcoming.length === 0 && <li className="muted small">예정된 일정이 없어요. 챗봇에 “내일 오후 3시에 병원”처럼 알려주세요.</li>}
                {upcoming.map((s) => (
                  <li key={s.id}>
                    <Link href={`/calendar?date=${s.local_date}&item=${s.id}`} className="list-row">
                      <span className="date-box is-planned">
                        <span className="tiny">{Number(s.local_date.slice(5, 7))}월</span>
                        <b className="num">{Number(s.local_date.slice(8))}</b>
                      </span>
                      <div className="grow">
                        <div className="ellipsis" style={{ fontWeight: 600 }}>
                          {s.title}
                        </div>
                        <div className="muted small num">
                          {s.all_day ? "시간 미정" : fmtTime(s.starts_at)} · {s.local_date === TODAY ? "오늘" : `D-${dday(s.local_date, TODAY)}`}
                        </div>
                      </div>
                      <CatChip cat={catOf(s.type)} dashed />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card">
            <div className="card-head">
              <h2>
                최근 다이어리
              </h2>
              <Link href="/diary" className="link-more">
                전체 <Icon name="right" size={16} />
              </Link>
            </div>
            {recentDiaries.length === 0 ? <p className="muted small">저장한 다이어리가 없어요.</p> : <ul className="list">
              {recentDiaries.map((d) => <li key={d.id}><Link href={`/diary/${d.id}`} className="list-row">
                <div className="polaroid" style={{ width: 64, height: 64, flex: "none" }}>
                  {d.cover_photo_url ? /* eslint-disable-next-line @next/next/no-img-element -- signed backend photo */
                    <img src={d.cover_photo_url} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : <span aria-hidden="true">📖</span>}
                </div>
                <div className="grow"><strong className="ellipsis" style={{ display: "block" }}>{d.title}</strong><span className="muted small num">{d.period_start} ~ {d.period_end}</span></div>
                <Icon name="right" size={16} className="muted" />
              </Link></li>)}
            </ul>}
          </section>
        </div>
      </div>
    </div>
  );
}
