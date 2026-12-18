import { TODAY, activityById, categories, type ActivityType, type Photo } from "./data";

/**
 * 목업용 자연어 사진 검색 (FR-031). 실제 해석은 백엔드가 한다.
 * 날짜·코멘트·태그·연결 활동의 텍스트만 검색하고 이미지 내용은 보지 않는다.
 */
export type Condition = { kind: "year" | "month" | "season" | "activity" | "word"; value: string; label: string };

const thisYear = Number(TODAY.slice(0, 4));
const seasons: Record<string, number[]> = { 봄: [3, 4, 5], 여름: [6, 7, 8], 가을: [9, 10, 11], 겨울: [12, 1, 2] };
const activityWords: Record<string, ActivityType> = { 산책: "walk", 미용: "grooming", 병원: "vet" };
const stopWords = new Set(["사진", "사진만", "찾아줘", "보여줘", "찍은", "간", "한", "했던", "때", "그중", "것만", "에서"]);

export function parseQuery(query: string): Condition[] {
  const out: Condition[] = [];
  for (const raw of query.replace(/[,.]/g, " ").split(/\s+/)) {
    const word = raw.replace(/^#/, "");
    if (!word || stopWords.has(word)) continue;
    const year = word === "올해" ? thisYear : word === "작년" ? thisYear - 1 : Number(/^(20\d\d)년?$/.exec(word)?.[1]);
    const ym = /^(20\d\d)-(\d\d)$/.exec(word);
    const month = /^(\d{1,2})월$/.exec(word);
    if (ym) {
      out.push({ kind: "year", value: ym[1], label: `${ym[1]}년` }, { kind: "month", value: String(Number(ym[2])), label: `${Number(ym[2])}월` });
    } else if (year) out.push({ kind: "year", value: String(year), label: `${year}년` });
    else if (month) out.push({ kind: "month", value: String(Number(month[1])), label: `${Number(month[1])}월` });
    else if (seasons[word]) out.push({ kind: "season", value: word, label: `${word} (${seasons[word][0]}~${seasons[word][2]}월)` });
    else if (activityWords[word]) out.push({ kind: "activity", value: activityWords[word], label: `활동: ${word}` });
    else out.push({ kind: "word", value: word, label: `“${word}” 설명·태그` });
  }
  return out;
}

export function matchPhoto(p: Photo, conditions: Condition[]) {
  const activity = activityById(p.activityId);
  const month = Number(p.date.slice(5, 7));
  return conditions.every((c) => {
    switch (c.kind) {
      case "year":
        return p.date.startsWith(c.value);
      case "month":
        return month === Number(c.value);
      case "season":
        return seasons[c.value].includes(month);
      case "activity":
        return activity?.category === c.value;
      case "word":
        return [p.comment, ...p.tags, activity?.title ?? "", activity ? categories[activity.category].label : ""].some((t) => t.includes(c.value));
    }
  });
}
