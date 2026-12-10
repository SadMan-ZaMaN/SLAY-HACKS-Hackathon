/** Pieces per hour as a whole number: 136.88 -> "137". */
export const perHour = (n: number) => Math.round(n).toLocaleString("en");

/** A fraction as a percentage: 0.547 -> "55%". */
export const percent = (fraction: number) => `${Math.round(fraction * 100)}%`;

/**
 * A chance as a percentage that never rounds away the doubt: 0.996 is "over 99%",
 * not "100%", and 0.003 is "under 1%", not "0%". Only certainty says 0% or 100%.
 * `short` (">99%", "<1%") is for big figures where space is tight.
 */
export function chance(fraction: number, short = false): string {
  if (fraction > 0 && fraction < 0.01) return short ? "<1%" : "under 1%";
  if (fraction > 0.99 && fraction < 1) return short ? ">99%" : "over 99%";
  return percent(fraction);
}

/** A whole number of things with thousands separators: 6500 -> "6,500". */
export const count = (n: number) => Math.round(n).toLocaleString("en");

/** A YYYY-MM-DD date as "Mon 21 Dec". Read as a local date, so no time zone can move it a day. */
export function dayLabel(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" }).format(localDate(iso));
}

/** A YYYY-MM-DD date as midnight in the phone's own time zone. */
export function localDate(iso: string): Date {
  const [year = 1970, month = 1, day = 1] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

/** Working time left, from the forecast's days (today counts for its unsaved hours): 5.25 -> "5 working days and 2 hours". */
export function workingTimeLeft(days: number, hoursPerDay = 8): string {
  const whole = Math.floor(days + 1e-9);
  const hours = Math.round((days - whole) * hoursPerDay);
  const parts = [whole > 0 ? plural(whole, "working day") : null, hours > 0 ? plural(hours, "hour") : null].filter(Boolean);
  return parts.length > 0 ? parts.join(" and ") : "no working time";
}

/** "Rahima", "Rahima and Karim", "Rahima, Karim and Shirin". */
export function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** "1 move", "7 moves". */
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Today's date in the user's local time, e.g. "Monday 7 December". */
export function todayLabel(date = new Date()): string {
  return new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" }).format(date);
}

/** A saved time on the phone's own clock, e.g. "8:05 AM". */
export const clockTime = (iso: string) =>
  new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" }).format(new Date(iso));

/**
 * Today's date as YYYY-MM-DD in the user's own time zone. Not toISOString(),
 * which uses UTC: in Dhaka (UTC+6) that still says yesterday until 6 in the morning.
 */
export function localIsoDate(date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
