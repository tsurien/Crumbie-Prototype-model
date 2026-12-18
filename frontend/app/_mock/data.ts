/**
 * Frontend sample data and display helpers. Persisted records are loaded from the backend API.
 * Requirement IDs align with planning and design v2.9.
 */

export function todayKst() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(new Date());
}

export const TODAY = todayKst();

/* ---------- 반려동물: 계정당 한 마리 (FR-005, FR-006) ---------- */

/** 생활 상태 (FR-007). 양도·분양은 moved, 사망은 deceased */
export type PetStatus = "living" | "moved" | "deceased";
export type AgeUnit = "year" | "month";

export type Pet = {
  name: string;
  species: "dog" | "cat";
  age: number; // 입력한 나이 수치
  ageUnit: AgeUnit; // 세 / 개월
  ageBaseDate: string; // 나이 입력 기준일
  birth: string | null; // 생년월일 (선택)
  adoption: string | null; // 입양일 (선택)
  status: PetStatus;
};

export const initialPet: Pet = {
  name: "초코",
  species: "dog",
  age: 3,
  ageUnit: "year",
  ageBaseDate: "2026-10-01",
  birth: "2023-04-02",
  adoption: null,
  status: "living",
};

export const statusLabel: Record<PetStatus, string> = {
  living: "함께 생활 중",
  moved: "새 가족에게 갔어요",
  deceased: "무지개다리를 건넜어요",
};

export const speciesLabel = { dog: "강아지", cat: "고양이" } as const;
export const speciesEmoji = { dog: "🐶", cat: "🐱" } as const;
export const ageUnitLabel: Record<AgeUnit, string> = { year: "세", month: "개월" };

/** 화면에 보여줄 이름. 사망 상태일 때만 이름 뒤에 🌈를 붙인다 (FR-065) */
export const petLabel = (pet: Pet) => (pet.status === "deceased" ? `${pet.name}🌈` : pet.name);

/** Completed months; if the original day is absent, the target month's final day completes it. */
export function monthsSince(startDate: string, endDate = todayKst()) {
  const [year, month, day] = startDate.split("-").map(Number);
  const [endYear, endMonth, endDay] = endDate.split("-").map(Number);
  const start = Date.UTC(year, month - 1, day);
  const end = Date.UTC(endYear, endMonth - 1, endDay);
  if (end < start) return 0;

  let months = (endYear - year) * 12 + (endMonth - month);
  const targetIndex = month - 1 + months;
  const targetYear = year + Math.floor(targetIndex / 12);
  const targetMonth = targetIndex % 12 + 1;
  const targetLastDay = new Date(Date.UTC(targetYear, targetMonth, 0)).getUTCDate();
  const targetDay = Math.min(day, targetLastDay);
  if (end < Date.UTC(targetYear, targetMonth - 1, targetDay)) months -= 1;
  return Math.max(months, 0);
}

export function ageText(pet: Pet) {
  const today = todayKst();
  if (pet.birth) {
    const months = monthsSince(pet.birth, today);
    return months >= 12 ? `${Math.floor(months / 12)}살` : `${months}개월`;
  }
  const elapsedMonths = monthsSince(pet.ageBaseDate, today);
  if (pet.ageUnit === "month") {
    const months = pet.age + elapsedMonths;
    return months >= 12 ? `약 ${Math.floor(months / 12)}살` : `약 ${months}개월`;
  }
  return `약 ${pet.age + Math.floor(elapsedMonths / 12)}살`;
}

/* ---------- 활동·일정 ---------- */

/** 활동은 산책·병원·미용 3종 (FR-056). health는 건강 메모·몸무게·투약 일정 표시에만 쓰고 통계에 넣지 않는다. */
export type ActivityType = "walk" | "grooming" | "vet";
export type Category = ActivityType | "health" | "other";

export const activityTypes: ActivityType[] = ["walk", "vet", "grooming"];

export const categories: Record<Category, { label: string; color: string; icon: string }> = {
  walk: { label: "산책", color: "var(--cat-walk)", icon: "paw" },
  vet: { label: "병원", color: "var(--cat-vet)", icon: "stethoscope" },
  grooming: { label: "미용", color: "var(--cat-grooming)", icon: "scissors" },
  health: { label: "건강", color: "var(--cat-health)", icon: "scale" },
  other: { label: "기타", color: "var(--cat-health)", icon: "paw" },
};

export type DateSource = "user" | "posting_default";

/** 확정 활동. 챗봇에 글·음성 전사문으로 남긴 기록만 활동이 된다 (FR-032) */
export type Activity = {
  id: string;
  date: string;
  category: ActivityType;
  title: string;
  slot: string | null; // 시간대. null = 미입력 (FR-034)
  source: "text" | "voice";
};

export const activities: Activity[] = [
  { id: "a1", date: "2026-12-09", category: "walk", title: "첫눈 산책 50분", slot: null, source: "text" },
  { id: "a2", date: "2026-12-08", category: "walk", title: "동네 산책 25분", slot: "오후", source: "voice" },
  { id: "a3", date: "2026-12-06", category: "walk", title: "속초 모래사장 산책", slot: "아침", source: "text" },
  { id: "a4", date: "2026-12-05", category: "walk", title: "속초 겨울 바다 산책", slot: "오후", source: "text" },
  { id: "a5", date: "2026-12-03", category: "grooming", title: "전체 미용", slot: "오후", source: "text" },
  { id: "a6", date: "2026-12-01", category: "walk", title: "아침 산책 30분", slot: "아침", source: "text" },
  { id: "a7", date: "2026-12-01", category: "walk", title: "저녁 산책 20분", slot: "저녁", source: "voice" },
  { id: "a8", date: "2026-11-28", category: "walk", title: "동네 산책 30분", slot: null, source: "text" },
  { id: "a9", date: "2026-11-24", category: "walk", title: "한강공원 단풍 산책", slot: "오후", source: "text" },
  { id: "a10", date: "2026-11-15", category: "vet", title: "튼튼동물병원 다녀옴", slot: "아침", source: "text" },
  { id: "a11", date: "2026-11-14", category: "walk", title: "공원 산책 40분", slot: "저녁", source: "text" },
  { id: "a12", date: "2026-11-10", category: "grooming", title: "발톱 정리", slot: null, source: "text" },
  { id: "a13", date: "2026-07-19", category: "walk", title: "여름밤 산책", slot: "저녁", source: "text" },
  { id: "a14", date: "2025-08-03", category: "walk", title: "바닷가 산책", slot: "오후", source: "text" },
  { id: "a15", date: "2025-07-12", category: "walk", title: "계곡 옆길 산책", slot: "아침", source: "text" },
];

/** 반복 일정 회차 상태 (FR-053, FR-054) */
export type OccurrenceStatus = "planned" | "done" | "skipped";

export type Schedule = {
  id: string;
  date: string;
  category: Category;
  title: string;
  time: string | null;
  repeat?: string;
  status?: OccurrenceStatus;
  activityId?: string; // 완료 회차에 연결한 기존 활동
};

export const schedules: Schedule[] = [
  { id: "s8", date: "2026-11-10", category: "health", title: "심장사상충 예방약", time: "20:00", repeat: "매월 10일", status: "done" },
  { id: "s0", date: "2026-12-03", category: "grooming", title: "전체 미용 예약", time: "14:00", status: "done", activityId: "a5" },
  { id: "s1", date: "2026-12-10", category: "health", title: "심장사상충 예방약", time: "20:00", repeat: "매월 10일" },
  { id: "s2", date: "2026-12-12", category: "walk", title: "산책 모임", time: "10:00", repeat: "매주 토요일" },
  { id: "s3", date: "2026-12-15", category: "vet", title: "종합백신 3차", time: "11:00" },
  { id: "s4", date: "2026-12-19", category: "walk", title: "산책 모임", time: "10:00", repeat: "매주 토요일" },
  { id: "s5", date: "2026-12-20", category: "grooming", title: "발톱 정리", time: "15:00" },
  { id: "s6", date: "2026-12-26", category: "walk", title: "산책 모임", time: "10:00", repeat: "매주 토요일" },
  { id: "s7", date: "2027-01-10", category: "health", title: "심장사상충 예방약", time: "20:00", repeat: "매월 10일" },
];

/* ---------- 사진 ---------- */

export type Photo = {
  id: string;
  date: string; // 활동일 (화면에 표시하는 날짜)
  takenAt: string | null; // 촬영일 (EXIF 참고값). null = 확인 안 됨
  postedAt: string; // 게시일
  dateSource: DateSource; // 활동일 출처 (FR-027)
  activityId: string | null; // 연결된 활동
  comment: string; // 빈 문자열 = 설명 없이 사진만 등록 (FR-022)
  tags: string[]; // 주제 태그 (활동 건수로 세지 않음)
  hue: number; // 플레이스홀더 그라데이션
  scene: string; // 플레이스홀더 이모지
  /** 백엔드 연결 후: 실제 이미지 주소(서명 URL). 있으면 플레이스홀더 대신 이미지를 그린다. */
  url?: string;
  thumbUrl?: string;
  /** 백엔드 연결 후: 연결된 활동 요약 */
  activity?: { id: string; type: Category; title: string; date: string } | null;
};

export const photos: Photo[] = [
  { id: "p1", date: "2026-12-09", takenAt: "2026-12-09", postedAt: "2026-12-09", dateSource: "posting_default", activityId: "a1", comment: "첫눈 오는 날 산책, 코에 눈 묻힘", tags: ["첫눈", "눈"], hue: 205, scene: "❄️" },
  { id: "p2", date: "2026-12-08", takenAt: "2026-12-08", postedAt: "2026-12-08", dateSource: "posting_default", activityId: null, comment: "햇살 맛집 창가에서 낮잠", tags: ["낮잠", "창가"], hue: 32, scene: "💤" },
  { id: "p3", date: "2026-12-07", takenAt: "2026-12-06", postedAt: "2026-12-07", dateSource: "posting_default", activityId: null, comment: "", tags: [], hue: 265, scene: "📷" },
  { id: "p4", date: "2026-12-06", takenAt: "2026-12-06", postedAt: "2026-12-07", dateSource: "user", activityId: "a3", comment: "숙소 앞 모래사장", tags: ["여행", "모래사장"], hue: 40, scene: "🏖️" },
  { id: "p5", date: "2026-12-05", takenAt: "2026-12-05", postedAt: "2026-12-07", dateSource: "user", activityId: "a4", comment: "속초 겨울 바다", tags: ["여행", "바다"], hue: 195, scene: "🌊" },
  { id: "p6", date: "2026-12-03", takenAt: "2026-12-03", postedAt: "2026-12-03", dateSource: "posting_default", activityId: "a5", comment: "미용하고 동그래짐", tags: ["동글동글"], hue: 320, scene: "✂️" },
  { id: "p7", date: "2026-11-28", takenAt: null, postedAt: "2026-11-28", dateSource: "posting_default", activityId: null, comment: "간식 앞에서는 얌전해요", tags: ["간식"], hue: 18, scene: "🍪" },
  { id: "p8", date: "2026-11-24", takenAt: "2026-11-24", postedAt: "2026-11-25", dateSource: "user", activityId: "a9", comment: "한강공원 단풍 산책", tags: ["한강공원", "단풍"], hue: 25, scene: "🍁" },
  { id: "p9", date: "2026-11-15", takenAt: "2026-11-15", postedAt: "2026-11-15", dateSource: "posting_default", activityId: "a10", comment: "예방접종 잘 참았어요", tags: ["예방접종"], hue: 190, scene: "💉" },
  { id: "p10", date: "2026-07-19", takenAt: "2026-07-19", postedAt: "2026-07-19", dateSource: "posting_default", activityId: "a13", comment: "해 지고 나서 여름밤 산책", tags: ["여름밤"], hue: 235, scene: "🌙" },
  { id: "p11", date: "2025-08-16", takenAt: null, postedAt: "2026-10-01", dateSource: "user", activityId: null, comment: "선풍기 앞자리 차지", tags: ["집"], hue: 170, scene: "🌀" },
  { id: "p12", date: "2025-08-03", takenAt: null, postedAt: "2026-10-01", dateSource: "user", activityId: "a14", comment: "초코가 처음 본 바다", tags: ["여행", "바다"], hue: 200, scene: "🌊" },
  { id: "p13", date: "2025-07-12", takenAt: null, postedAt: "2026-10-01", dateSource: "user", activityId: "a15", comment: "계곡 물소리 들으며 걷기", tags: ["여행", "계곡"], hue: 140, scene: "🏞️" },
];

/* ---------- 건강 ---------- */

/** 몸무게 입력 출처 (FR-039) */
export type MeasureSource = "chat" | "document";
export const measureSourceLabel: Record<MeasureSource, string> = { chat: "챗봇 입력", document: "진단서 추출" };

export type Weight = { id: string; date: string; kg: number; source: MeasureSource };
export const weights: Weight[] = [
  { id: "w1", date: "2026-07-05", kg: 3.6, source: "chat" },
  { id: "w2", date: "2026-08-02", kg: 3.8, source: "chat" },
  { id: "w3", date: "2026-09-06", kg: 3.9, source: "chat" },
  { id: "w4", date: "2026-10-04", kg: 4.0, source: "chat" },
  { id: "w5", date: "2026-11-15", kg: 4.1, source: "document" },
  { id: "w6", date: "2026-12-09", kg: 4.2, source: "chat" },
];

/** 진료 이력: 보호자가 승인한 진단서·검사결과지·처방전에서만 만든다 (FR-041). 통계에는 넣지 않는다 (FR-062) */
export type MedicalVisit = {
  id: string;
  date: string;
  hospital: string;
  kind: "진료" | "검사" | "처방" | "접종";
  summary: string;
  items: string[];
};
export const medicalVisits: MedicalVisit[] = [
  { id: "m1", date: "2026-11-15", hospital: "튼튼동물병원", kind: "접종", summary: "종합백신(DHPPL) 2차 접종", items: ["DHPPL 2차", "몸무게 4.1kg", "다음 접종 예정일 12/15"] },
  { id: "m2", date: "2026-10-21", hospital: "튼튼동물병원", kind: "진료", summary: "귀 가려움으로 내원", items: ["외이도 세정", "귀 세정제 처방 (7일)"] },
  { id: "m3", date: "2026-06-11", hospital: "튼튼동물병원", kind: "검사", summary: "정기 건강검진", items: ["혈액검사", "심장사상충 검사"] },
];

/** 건강 프로필 (FR-038). 빈 문자열 = 미기록. "없음"과 구분한다. */
export type HealthProfile = { neutered: string; allergy: string; conditions: string };
export const healthProfile: HealthProfile = { neutered: "중성화 완료", allergy: "", conditions: "없음 (보호자 확인)" };

/** 건강 메모: 챗봇에 말한 증상·투약 등 보호자 진술 (FR-036, FR-042) */
export type HealthNote = { id: string; date: string; type: "증상" | "투약"; text: string; visitId: string | null };
export const healthNotes: HealthNote[] = [
  { id: "h1", date: "2026-12-09", type: "증상", text: "산책 다녀와서 기침을 두 번 했어요.", visitId: null },
  { id: "h2", date: "2026-11-10", type: "투약", text: "저녁에 심장사상충 예방약을 먹였어요.", visitId: null },
  { id: "h3", date: "2026-10-21", type: "증상", text: "며칠 전부터 귀를 자주 긁어요.", visitId: "m2" },
];

/* ---------- 다이어리 ---------- */

export type DiaryBlock = { text: string; activityId: string; photoId?: string };
export type Diary = {
  id: string;
  title: string;
  from: string;
  to: string;
  topic: string | null; // 선택 주제 (예: 여행)
  photoIds: string[]; // 다이어리 전용 사진 사본 1~2장
  created: string;
  body: DiaryBlock[];
};

export const diaries: Diary[] = [
  {
    id: "d1",
    title: "초코의 첫눈 일주일",
    from: "2026-12-03",
    to: "2026-12-09",
    topic: null,
    photoIds: ["p1", "p6"],
    created: "2026-12-09",
    body: [
      { text: "목요일에는 전체 미용을 했다. 미용을 마친 초코는 얼굴이 동그래졌다.", activityId: "a5", photoId: "p6" },
      { text: "수요일, 첫눈이 내렸다. 초코와 50분 동안 산책했고 코에는 눈이 묻어 있었다.", activityId: "a1", photoId: "p1" },
    ],
  },
  {
    id: "d2",
    title: "단풍이 지던 날들",
    from: "2026-11-01",
    to: "2026-11-30",
    topic: "산책",
    photoIds: ["p8"],
    created: "2026-12-01",
    body: [
      { text: "14일 저녁에는 공원을 40분 걸었다.", activityId: "a11" },
      { text: "24일 오후, 한강공원에서 단풍을 보며 산책했다.", activityId: "a9", photoId: "p8" },
      { text: "28일에는 동네를 30분 걸었다.", activityId: "a8" },
    ],
  },
  {
    id: "d3",
    title: "초코가 처음 본 바다",
    from: "2025-07-01",
    to: "2025-08-31",
    topic: "여행",
    photoIds: ["p12", "p13"],
    created: "2026-10-02",
    body: [
      { text: "7월 12일 아침에는 계곡 물소리를 들으며 옆길을 걸었다.", activityId: "a15", photoId: "p13" },
      { text: "8월 3일, 초코가 처음으로 바다를 봤다. 오후에 바닷가를 산책했다.", activityId: "a14", photoId: "p12" },
    ],
  },
];

/* ---------- 챗봇 대화 ---------- */

export const chatSessions = [
  { id: "c2", title: "작년 여름 사진 찾기", date: "2026-12-10", group: "오늘" },
  { id: "c1", title: "첫눈 산책 기록", date: "2026-12-09", group: "이번 주" },
  { id: "c3", title: "지난주 여행 일지 만들기", date: "2026-12-09", group: "이번 주" },
  { id: "c4", title: "포도 먹어도 되는지 질문", date: "2026-12-08", group: "이번 주" },
  { id: "c5", title: "종합백신 일정 등록", date: "2026-12-07", group: "이번 주" },
  { id: "c6", title: "튼튼동물병원 진단서 정리", date: "2026-11-15", group: "지난달" },
];

/* ---------- 알림 (FR-057~FR-059) ---------- */

export type MailStatus = "sent" | "failed";
export type AppNotification = {
  id: string;
  title: string;
  body: string;
  at: string;
  read: boolean;
  mail: MailStatus;
  href: string; // 관련 항목
};

export const notifications: AppNotification[] = [
  { id: "n1", title: "12월 10일 20:00 심장사상충 예방약", body: "매월 10일에 반복하는 일정이에요.", at: "2026-12-09 20:00", read: false, mail: "sent", href: "/calendar?date=2026-12-10&item=s1" },
  { id: "n2", title: "12월 3일 14:00 전체 미용 예약", body: "예약한 일정이 하루 남았어요.", at: "2026-12-02 20:00", read: false, mail: "failed", href: "/calendar?date=2026-12-03&item=s0" },
  { id: "n3", title: "11월 10일 20:00 심장사상충 예방약", body: "매월 10일에 반복하는 일정이에요.", at: "2026-11-09 20:00", read: true, mail: "sent", href: "/calendar?date=2026-11-10&item=s8" },
];

export const accountEmail = "me@example.com";

/* ---------- 공통 함수 ---------- */

/** 목록 항목에서 상세로 이동하는 주소 (FR-010, FR-011) */
export const photoHref = (id: string) => `/photos?photo=${id}`;
export const calendarHref = (item: { id: string; date: string }) => `/calendar?date=${item.date}&item=${item.id}`;

export const activityById = (id: string | null | undefined) => activities.find((a) => a.id === id) ?? null;
export const photoById = (id: string) => photos.find((p) => p.id === id)!;

export function toDate(d: string) {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(y, m - 1, day);
}

export function toIso(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function fmtDate(d: string, withYear = false) {
  const date = toDate(d);
  const wd = "일월화수목금토"[date.getDay()];
  return `${withYear ? `${date.getFullYear()}년 ` : ""}${date.getMonth() + 1}월 ${date.getDate()}일 (${wd})`;
}

/** 12.9 형태의 짧은 날짜 */
export const shortDate = (d: string) => `${Number(d.slice(5, 7))}.${Number(d.slice(8, 10))}`;

export type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;
/** 같은 이름의 쿼리가 여러 개면 첫 값만 쓴다 */
export const firstParam = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
