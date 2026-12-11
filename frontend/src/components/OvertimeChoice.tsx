import type { Outlook, OvertimeYear } from "../api/types";
import { chance, count } from "../lib/format";

interface Props {
  /** The same futures with 0, 1 and 2 hours of overtime a day. */
  whatIfs: Outlook[];
  /** The overtime already worked this year: a choice that needs more than is left can't be chosen. */
  year: OvertimeYear;
  value: number;
  onChange: (hours: number) => void;
}

const labelFor = (hours: number) => (hours === 0 ? "No overtime" : `${hours} hour${hours === 1 ? "" : "s"} a day`);

/**
 * Overtime as a what-if: the chance with each choice, side by side. They're played
 * out on the same futures, so the differences come from the overtime, not luck.
 * Choosing one shows it in the chart and the order check below. Each also says what it
 * costs the people on the line: extra hours each, until the order is typically sewn.
 * A choice that needs more overtime than each worker has left this year is shown but
 * can't be chosen: the law's yearly limit isn't a what-if.
 */
export function OvertimeChoice({ whatIfs, year, value, onChange }: Props) {
  return (
    <div>
      <div
        role="group"
        aria-label="Chance to ship on time with each choice of overtime. Choose one to see it below."
        className="grid grid-cols-3 border-t border-ink"
      >
        {whatIfs.map((option, i) => {
          const selected = option.overtime_hours === value;
          const allowed = option.within_yearly_limit;
          const cost =
            option.overtime_hours === 0 ? "8-hour days"
            : option.overtime_per_worker === null ? "For over a year"
            : `${option.overtime_per_worker} extra hours each`;
          return (
            <button
              key={option.overtime_hours}
              type="button"
              aria-pressed={selected}
              disabled={!allowed}
              onClick={() => onChange(option.overtime_hours)}
              className={`group min-w-0 py-4 text-left disabled:cursor-default lg:py-5 ${allowed ? "cursor-pointer" : ""} ${
                i === 0 ? "pr-3 lg:pr-6" : "border-l border-hairline px-3 lg:px-6"
              }`}
            >
              <span className={`block text-[15px] leading-snug ${selected ? "font-semibold text-ink" : "text-muted"}`}>{labelFor(option.overtime_hours)}</span>
              <span
                className={`mt-2 block font-mono text-[30px] leading-none font-medium tracking-[-0.05em] decoration-2 underline-offset-[10px] transition-[text-decoration-color] sm:text-[38px] lg:text-[42px] ${
                  !allowed ? "text-muted" : selected ? "underline decoration-current" : "underline decoration-transparent group-hover:decoration-hairline"
                }`}
              >
                {chance(option.chance_on_time, true)}
              </span>
              <span className="mt-3 block text-[13px] leading-snug text-muted">{cost}</span>
              {!allowed && <span className="mt-1 block text-[13px] leading-snug text-alert-ink">Over the yearly limit</span>}
            </button>
          );
        })}
      </div>
      <p className="mt-3 max-w-[72ch] text-[13px] leading-snug text-muted">
        Overtime every working day until it's sewn. The Labour Act allows 2 hours a day at most, and {count(year.yearly_limit)} hours in 52 weeks:
        each worker has <span className={year.left_this_year === 0 ? "text-alert-ink" : "text-ink"}>{count(year.left_this_year)} left</span>.
      </p>
    </div>
  );
}
