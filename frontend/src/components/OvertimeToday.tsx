import { Check } from "@phosphor-icons/react";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api } from "../api/client";
import type { DayRecord, OvertimeYear } from "../api/types";
import { count, dayLabel, plural } from "../lib/format";
import { Notice } from "./Notice";

interface Props {
  day: string;
  today: DayRecord;
  onSaved: (day: DayRecord) => void;
}

const MOST_HOURS = 6; // the API refuses more: a 14-hour day is a typing mistake
const INPUT =
  "w-full border border-hairline bg-ground px-3 py-2.5 font-mono text-[17px] focus:border-ink focus:outline-none aria-[invalid=true]:border-alert";
const wholeNumber = (text: string) => /^\d+$/.test(text.trim());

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

  // The year's total, again after every save.
  useEffect(() => {
    const controller = new AbortController();
    api
      .overtimeYear(day, controller.signal)
      .then(setYear)
      .catch(() => {}); // the form still works; the total just doesn't show
    return () => controller.abort();
  }, [day, today.overtime_hours]);

  const hoursValue = hours.trim() === "" ? 0 : Number(hours);
  const hoursProblem =
    hours.trim() !== "" && (!wholeNumber(hours) || hoursValue > MOST_HOURS) ? `A whole number of hours, 0 to ${MOST_HOURS}.` : null;
  const finishedProblem =
    finished.trim() !== "" && !wholeNumber(finished) ? "A whole number of shirts."
    : hoursValue > 0 && finished.trim() === "" ? "How many shirts were finished in the overtime?"
    : hoursValue === 0 && Number(finished) > 0 ? "Enter the overtime hours too."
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
      setSaved(hoursValue === 0 ? "Saved: no overtime today." : `Saved: ${plural(hoursValue, "hour")}, ${count(shirts)} shirts.`);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="overtime-title">
      <h2 id="overtime-title" className="heading">
        Overtime today
      </h2>
      <p className="mt-1 max-w-[60ch] text-sm text-muted">
        After the 8 regular hours. The sheet has no column for it, so count the shirts finished at the end of the line.
      </p>

      <form onSubmit={submit} noValidate className="mt-6 grid max-w-xl gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-start">
        <div>
          <label htmlFor="overtime-hours" className="block text-[15px] font-medium">
            Hours
          </label>
          <input
            id="overtime-hours"
            className={`mt-2 ${INPUT}`}
            value={hours}
            placeholder="0"
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={tried && hoursProblem !== null}
            aria-describedby="overtime-hours-note"
            onChange={(e) => setHours(e.target.value.replace(/\s/g, ""))}
          />
          {tried && hoursProblem ? (
            <p id="overtime-hours-note" className="mt-1.5 text-[13px] text-alert-ink">
              {hoursProblem}
            </p>
          ) : hoursValue > 2 && !hoursProblem ? (
            <p id="overtime-hours-note" className="mt-1.5 text-[13px] text-alert-ink">
              More than the 2 hours a day the law allows. It's saved as it happened, and counted against the limits.
            </p>
          ) : null}
        </div>
        <div>
          <label htmlFor="overtime-finished" className="block text-[15px] font-medium">
            Shirts finished
          </label>
          <input
            id="overtime-finished"
            className={`mt-2 ${INPUT}`}
            value={finished}
            placeholder="0"
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={tried && finishedProblem !== null}
            aria-describedby="overtime-finished-error"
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
          {saving ? "Saving…" : "Save"}
        </button>
      </form>

      <div className="mt-4 max-w-xl" aria-live="polite">
        {saved && (
          <p className="flex items-center gap-2 text-[15px]">
            <Check weight="bold" className="size-4" aria-hidden="true" />
            {saved}
          </p>
        )}
        {problem && <Notice title="Couldn't save the overtime">{problem}</Notice>}
      </div>

      {year && <YearSoFar year={year} />}
    </section>
  );
}

/** Each worker's overtime in the last 52 weeks and 7 days, against the law's limits. */
function YearSoFar({ year }: { year: OvertimeYear }) {
  const overYear = year.used_this_year > year.yearly_limit;
  const overWeek = year.used_this_week > year.weekly_limit;
  const longDays = year.days_over_daily_limit;

  return (
    <div className="mt-8 max-w-xl border-t border-hairline pt-5">
      <p className="text-[15px]">Overtime each worker has worked</p>
      <dl className="mt-4 grid grid-cols-2 gap-6">
        <UsedOf label="Last 52 weeks" used={year.used_this_year} limit={year.yearly_limit} />
        <UsedOf label="Last 7 days" used={year.used_this_week} limit={year.weekly_limit} />
      </dl>

      {(overYear || overWeek || longDays.length > 0) && (
        <ul className="mt-4 space-y-1 text-[13px] text-alert-ink">
          {overYear && <li>Over the yearly limit by {plural(year.used_this_year - year.yearly_limit, "hour")}. The order screen offers no overtime until it's back under.</li>}
          {overWeek && <li>Over the weekly limit: {year.used_this_week} hours in the last 7 days, where the law allows {year.weekly_limit}.</li>}
          {longDays.length > 0 && (
            <li>
              More than {year.daily_limit} hours on {longDays.length === 1 ? dayLabel(longDays[0] ?? "") : plural(longDays.length, "day")} in the last 52 weeks.
            </li>
          )}
        </ul>
      )}

      <p className="mt-4 text-[13px] leading-snug text-muted">
        The Labour Act allows 2 hours a day, 60 hours a week in all, and 56 a week on average over a year: {year.yearly_limit} hours of overtime
        in 52 weeks. Everyone on the line is counted as working all of it, so the count is never too low.
      </p>
    </div>
  );
}

/** "38 of 416 hours", with a bar: chalk red past the limit. */
export function UsedOf({ label, used, limit }: { label: string; used: number; limit: number }) {
  const over = used > limit;
  return (
    <div>
      <dt className="label-mono text-muted">{label}</dt>
      <dd className="mt-2">
        <span className={`font-mono text-[28px] leading-none font-medium tracking-[-0.04em] ${over ? "text-alert-ink" : ""}`}>{count(used)}</span>
        <span className="text-[15px] text-muted"> of {count(limit)} hours</span>
        <span className="mt-3 block h-1 bg-hairline" aria-hidden="true">
          <span className={`block h-full ${over ? "bg-alert" : "bg-ink"}`} style={{ width: `${Math.min(1, used / limit) * 100}%` }} />
        </span>
      </dd>
    </div>
  );
}
