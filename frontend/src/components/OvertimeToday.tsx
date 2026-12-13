import { Check } from "@phosphor-icons/react";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api } from "../api/client";
import type { DayRecord, OvertimeYear } from "../api/types";
import { count, dayLabel, plural } from "../lib/format";
import { useLang, type Lang } from "../lib/i18n";
import { Notice } from "./Notice";
import { RetryLink } from "./RetryButton";

interface Props {
  day: string;
  today: DayRecord;
  onSaved: (day: DayRecord) => void;
}

const MOST_HOURS = 6; // the API refuses more: a 14-hour day is a typing mistake
const INPUT =
  "w-full border border-field bg-ground px-3 py-2.5 font-mono text-[17px] focus:border-ink focus:outline-none aria-[invalid=true]:border-alert";
const wholeNumber = (text: string) => /^\d+$/.test(text.trim());

const EN = {
  hoursProblem: (most: number) => `A whole number of hours, 0 to ${most}.`,
  shirtsProblem: "A whole number of shirts.",
  howMany: "How many shirts were finished in the overtime?",
  hoursToo: "Enter the overtime hours too.",
  savedNone: "Saved: no overtime today.",
  savedSome: (hours: number, shirts: number) => `Saved: ${plural(hours, "hour")}, ${count(shirts)} shirts.`,
  tryAgain: "Try again.",
  cantYear: "Couldn't load the overtime worked this year.",
  title: "Overtime today",
  intro: "After the 8 regular hours. The sheet has no column for it, so count the shirts finished at the end of the line.",
  hours: "Hours",
  overLaw: "More than the 2 hours a day the law allows. It's saved as it happened, and counted against the limits.",
  shirts: "Shirts finished",
  saving: "Saving…",
  save: "Save",
  cantSave: "Couldn't save the overtime",
  eachWorker: "Overtime each worker has worked",
  year: "Last 52 weeks",
  week: "Last 7 days",
  overYear: (by: number) => `Over the yearly limit by ${plural(by, "hour")}. The order screen offers no overtime until it's back under.`,
  overWeek: (used: number, limit: number) => `Over the weekly limit: ${used} hours in the last 7 days, where the law allows ${limit}.`,
  longDays: (limit: number, days: string[]) =>
    `More than ${limit} hours on ${days.length === 1 ? dayLabel(days[0] ?? "") : plural(days.length, "day")} in the last 52 weeks.`,
  law: (yearly: number) =>
    `The Labour Act allows 2 hours a day, 60 hours a week in all, and 56 a week on average over a year: ${yearly} hours of overtime in 52 weeks. Everyone on the line is counted as working all of it, so the count is never too low.`,
  ofHours: (limit: string) => ` of ${limit} hours`,
};

const BN: typeof EN = {
  hoursProblem: (most: number) => `ঘণ্টা লিখুন পূর্ণ সংখ্যায়, 0 থেকে ${most}।`,
  shirtsProblem: "শার্টের সংখ্যা লিখুন পূর্ণ সংখ্যায়।",
  howMany: "ওভারটাইমে কতগুলো শার্ট শেষ হয়েছে?",
  hoursToo: "ওভারটাইমের ঘণ্টাও লিখুন।",
  savedNone: "সেভ হয়েছে: আজ কোনো ওভারটাইম নেই।",
  savedSome: (hours: number, shirts: number) => `সেভ হয়েছে: ${hours} ঘণ্টা, ${count(shirts)}টি শার্ট।`,
  tryAgain: "আবার চেষ্টা করুন।",
  cantYear: "এ বছরের ওভারটাইমের হিসাব আনা গেল না।",
  title: "আজকের ওভারটাইম",
  intro: "নিয়মিত 8 ঘণ্টার পরে। শিটে এর জন্য কোনো কলাম নেই, তাই লাইনের শেষে কতগুলো শার্ট শেষ হলো তা গুনুন।",
  hours: "ঘণ্টা",
  overLaw: "আইন দিনে 2 ঘণ্টার বেশি অনুমতি দেয় না। যা ঘটেছে তা-ই সেভ হবে, আর সীমার হিসাবে ধরা হবে।",
  shirts: "শেষ হওয়া শার্ট",
  saving: "সেভ হচ্ছে…",
  save: "সেভ করুন",
  cantSave: "ওভারটাইম সেভ করা গেল না",
  eachWorker: "প্রত্যেক কর্মী কত ঘণ্টা ওভারটাইম করেছেন",
  year: "গত 52 সপ্তাহ",
  week: "গত 7 দিন",
  overYear: (by: number) => `বছরের সীমার চেয়ে ${by} ঘণ্টা বেশি। সীমার নিচে না নামা পর্যন্ত অর্ডার স্ক্রিন কোনো ওভারটাইম প্রস্তাব করবে না।`,
  overWeek: (used: number, limit: number) => `সপ্তাহের সীমার বেশি: গত 7 দিনে ${used} ঘণ্টা, যেখানে আইন ${limit} ঘণ্টার অনুমতি দেয়।`,
  longDays: (limit: number, days: string[]) =>
    `গত 52 সপ্তাহে ${days.length === 1 ? dayLabel(days[0] ?? "", "bn") : `${days.length} দিন`} ${limit} ঘণ্টার বেশি ওভারটাইম হয়েছে।`,
  law: (yearly: number) =>
    `শ্রম আইনে দিনে 2 ঘণ্টা ওভারটাইম, সপ্তাহে মোট 60 ঘণ্টা কাজ, আর বছরজুড়ে গড়ে সপ্তাহে 56 ঘণ্টা কাজের অনুমতি আছে: 52 সপ্তাহে ${yearly} ঘণ্টা ওভারটাইম। লাইনের সবাই পুরো ওভারটাইম করেছেন ধরে গোনা হয়, তাই হিসাব কখনো কম হয় না।`,
  ofHours: (limit: string) => ` / ${limit} ঘণ্টা`,
};

const TEXT = { en: EN, bn: BN };

/**
 * The overtime the line worked after the regular hours, and the shirts finished in it:
 * the sheet only has the regular hours, so the order's count needs them from here.
 * Below it, each worker's overtime this year against the Labour Act's limits. More than
 * the legal 2 hours can be saved: a record says what happened, and it shows in red.
 */
export function OvertimeToday({ day, today, onSaved }: Props) {
  const [hours, setHours] = useState(today.overtime_hours > 0 ? String(today.overtime_hours) : "");
  const [finished, setFinished] = useState(today.overtime_hours > 0 ? String(today.overtime_finished) : "");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [year, setYear] = useState<OvertimeYear | null>(null);
  const [yearFailed, setYearFailed] = useState(false);
  const [yearAttempt, setYearAttempt] = useState(0);
  const lang = useLang();
  const t = TEXT[lang];

  // The year's total, again after every save.
  useEffect(() => {
    const controller = new AbortController();
    setYearFailed(false);
    api
      .overtimeYear(day, controller.signal)
      .then(setYear)
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setYear(null); // the form still works; the totals say they couldn't load rather than show old ones
        setYearFailed(true);
      });
    return () => controller.abort();
  }, [day, today.overtime_hours, yearAttempt]);

  const hoursValue = hours.trim() === "" ? 0 : Number(hours);
  const hoursProblem =
    hours.trim() !== "" && (!wholeNumber(hours) || hoursValue > MOST_HOURS) ? t.hoursProblem(MOST_HOURS) : null;
  const finishedProblem =
    finished.trim() !== "" && !wholeNumber(finished) ? t.shirtsProblem
    : hoursValue > 0 && finished.trim() === "" ? t.howMany
    : hoursValue === 0 && Number(finished) > 0 ? t.hoursToo
    : null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setTried(true);
    setSaved(null);
    setProblem(null);
    if (hoursProblem || finishedProblem) return;
    setSaving(true);
    try {
      const shirts = hoursValue > 0 ? Number(finished) : 0;
      onSaved(await api.saveOvertime(day, { hours: hoursValue, finished: shirts }));
      setSaved(hoursValue === 0 ? t.savedNone : t.savedSome(hoursValue, shirts));
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : t.tryAgain);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="overtime-title">
      <h2 id="overtime-title" className="heading">
        {t.title}
      </h2>
      <p className="mt-1 max-w-[60ch] text-sm text-muted">{t.intro}</p>

      <form onSubmit={submit} noValidate className="mt-6 grid max-w-xl gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-start">
        <div>
          <label htmlFor="overtime-hours" className="block text-[15px] font-medium">
            {t.hours}
          </label>
          <input
            id="overtime-hours"
            className={`mt-2 ${INPUT}`}
            value={hours}
            placeholder="0"
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={tried && hoursProblem !== null}
            aria-describedby={(tried && hoursProblem) || (hoursValue > 2 && !hoursProblem) ? "overtime-hours-note" : undefined}
            onChange={(e) => setHours(e.target.value.replace(/\s/g, ""))}
          />
          {tried && hoursProblem ? (
            <p id="overtime-hours-note" className="mt-1.5 text-[13px] text-alert-ink">
              {hoursProblem}
            </p>
          ) : hoursValue > 2 && !hoursProblem ? (
            <p id="overtime-hours-note" className="mt-1.5 text-[13px] text-alert-ink">
              {t.overLaw}
            </p>
          ) : null}
        </div>
        <div>
          <label htmlFor="overtime-finished" className="block text-[15px] font-medium">
            {t.shirts}
          </label>
          <input
            id="overtime-finished"
            className={`mt-2 ${INPUT}`}
            value={finished}
            placeholder="0"
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={tried && finishedProblem !== null}
            aria-describedby={tried && finishedProblem ? "overtime-finished-error" : undefined}
            onChange={(e) => setFinished(e.target.value.replace(/[\s,]/g, ""))}
          />
          {tried && finishedProblem && (
            <p id="overtime-finished-error" className="mt-1.5 text-[13px] text-alert-ink">
              {finishedProblem}
            </p>
          )}
        </div>
        <button
          type="submit"
          disabled={saving}
          className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50 sm:mt-[1.875rem]"
        >
          {saving ? t.saving : t.save}
        </button>
      </form>

      <div className="mt-4 max-w-xl" aria-live="polite">
        {saved && (
          <p className="flex items-center gap-2 text-[15px]">
            <Check weight="bold" className="size-4" aria-hidden="true" />
            {saved}
          </p>
        )}
        {problem && <Notice title={t.cantSave}>{problem}</Notice>}
      </div>

      {year && <YearSoFar year={year} lang={lang} />}
      {yearFailed && (
        <p className="mt-8 flex flex-wrap items-center gap-x-3 text-[13px] text-muted" role="alert">
          {t.cantYear}
          <RetryLink onClick={() => setYearAttempt((n) => n + 1)} />
        </p>
      )}
    </section>
  );
}

/** Each worker's overtime in the last 52 weeks and 7 days, against the law's limits. */
function YearSoFar({ year, lang }: { year: OvertimeYear; lang: Lang }) {
  const t = TEXT[lang];
  const overYear = year.used_this_year > year.yearly_limit;
  const overWeek = year.used_this_week > year.weekly_limit;
  const longDays = year.days_over_daily_limit;

  return (
    <div className="mt-8 max-w-xl border-t border-hairline pt-5">
      <p className="text-[15px]">{t.eachWorker}</p>
      <dl className="mt-4 grid grid-cols-2 gap-6">
        <UsedOf label={t.year} used={year.used_this_year} limit={year.yearly_limit} lang={lang} />
        <UsedOf label={t.week} used={year.used_this_week} limit={year.weekly_limit} lang={lang} />
      </dl>

      {(overYear || overWeek || longDays.length > 0) && (
        <ul className="mt-4 space-y-1 text-[13px] text-alert-ink">
          {overYear && <li>{t.overYear(year.used_this_year - year.yearly_limit)}</li>}
          {overWeek && <li>{t.overWeek(year.used_this_week, year.weekly_limit)}</li>}
          {longDays.length > 0 && <li>{t.longDays(year.daily_limit, longDays)}</li>}
        </ul>
      )}

      <p className="mt-4 text-[13px] leading-snug text-muted">{t.law(year.yearly_limit)}</p>
    </div>
  );
}

/** "38 of 416 hours", with a bar: chalk red past the limit. English unless told: the safeguards screen is English for now. */
export function UsedOf({ label, used, limit, lang = "en" }: { label: string; used: number; limit: number; lang?: Lang }) {
  const over = used > limit;
  return (
    <div>
      <dt className="label-mono text-muted">{label}</dt>
      <dd className="mt-2">
        <span className={`font-mono text-[28px] leading-none font-medium tracking-[-0.04em] ${over ? "text-alert-ink" : ""}`}>{count(used)}</span>
        <span className="text-[15px] text-muted">{TEXT[lang].ofHours(count(limit))}</span>
        <span className="mt-3 block h-1 bg-hairline" aria-hidden="true">
          <span className={`block h-full ${over ? "bg-alert" : "bg-ink"}`} style={{ width: `${Math.min(1, used / limit) * 100}%` }} />
        </span>
      </dd>
    </div>
  );
}
