/** Date helpers for API values ("YYYY-MM-DD"). The browser's local date is the user's date. */

const pad = (n: number) => String(n).padStart(2, "0");

const KST = "Asia/Seoul";
/** Date parts of an instant as seen in Korea (the service's business time zone). */
const kstParts = (d: Date) => {
  const f = new Intl.DateTimeFormat("en-CA", { timeZone: KST, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  return Object.fromEntries(f.formatToParts(d).map((x) => [x.type, x.value])) as Record<string, string>;
};

export const toIso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const todayIso = () => {
  const p = kstParts(new Date());
  return `${p.year}-${p.month}-${p.day}`;
};
export const parseIso = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const WEEKDAYS = "일월화수목금토";
export const fmtDay = (iso: string, withWeekday = false) => {
  const d = parseIso(iso);
  const base = `${d.getMonth() + 1}월 ${d.getDate()}일`;
  return withWeekday ? `${base} (${WEEKDAYS[d.getDay()]})` : base;
};
export const fmtShort = (iso: string) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}`;
/** Time of an ISO timestamp as "오후 3:00" in Korea time. */
export const fmtTime = (iso: string) => {
  const p = kstParts(new Date(iso));
  const h = Number(p.hour);
  return `${h < 12 ? "오전" : "오후"} ${h % 12 || 12}:${p.minute}`;
};
/** "HH:MM" of an ISO timestamp in Korea time, for <input type="time">. */
export const timeValue = (iso: string) => {
  const p = kstParts(new Date(iso));
  return `${p.hour}:${p.minute}`;
};
/** Korea-time instant for a date and optional "HH:MM" (all-day -> midnight). */
export const kstInstant = (date: string, time: string) => `${date}T${time || "00:00"}:00+09:00`;
