/** Pieces per hour as a whole number: 136.88 -> "137". */
export const perHour = (n: number) => Math.round(n).toLocaleString("en");

/** A fraction as a percentage: 0.547 -> "55%". */
export const percent = (fraction: number) => `${Math.round(fraction * 100)}%`;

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
