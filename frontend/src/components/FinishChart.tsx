import { useState, type KeyboardEvent } from "react";
import type { FinishDay } from "../api/types";
import { chance, count, dayLabel, localDate, percent } from "../lib/format";

interface Props {
  /** How many simulated futures finish sewing on each working day, in order. */
  days: FinishDay[];
  runs: number;
  sewBy: string;
  /** The day to read out before anything is pointed at, usually the typical finish. */
  typical: string | null;
  notFinished: number;
}

/** A clean scale for shares: 0.31 -> top 40% with a line every 10%. */
function scaleFor(largest: number) {
  const step = largest <= 0.25 ? 0.05 : largest <= 0.5 ? 0.1 : 0.2;
  const top = Math.max(step, Math.ceil(largest / step - 1e-9) * step);
  return { top, ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step) };
}

const weekday = (iso: string) => new Intl.DateTimeFormat("en-GB", { weekday: "short" }).format(localDate(iso));
const monthOf = (iso: string) => new Intl.DateTimeFormat("en-GB", { month: "short" }).format(localDate(iso));

/**
 * When sewing finishes, across 5,000 futures: one column per working day, as tall
 * as the share of futures that finish that day. Days up to the sew-by day are in
 * graphite; later ones in chalk red, because those futures ship late.
 */
export function FinishChart({ days, runs, sewBy, typical, notFinished }: Props) {
  const [active, setActive] = useState<number | null>(null);

  // Each day with its share of the futures and the running total: the share finished by its end.
  let total = 0;
  const rows = days.map((d) => {
    const share = d.runs / runs;
    total += share;
    return { ...d, share, doneBy: total, late: d.day > sewBy }; // ISO dates compare correctly as text
  });
  const first = rows[0];
  if (!first) {
    return <p className="text-[15px] text-muted">No future finishes sewing within a year at this pace.</p>;
  }

  const { top, ticks } = scaleFor(Math.max(...rows.map((r) => r.share)));
  const inTime = rows.filter((r) => !r.late).length;
  const typicalIndex = typical === null ? -1 : rows.findIndex((r) => r.day === typical);
  const shownIndex = active ?? Math.max(0, typicalIndex);
  const shown = rows[shownIndex];
  const pct = (value: number) => `${(value / top) * 100}%`;
  const labelEvery = Math.ceil(rows.length / 12);
  const markerLeft = `${(inTime / rows.length) * 100}%`;
  const markerOnRight = inTime > rows.length / 2;

  function onKeyDown(event: KeyboardEvent) {
    const last = rows.length - 1;
    const current = active ?? shownIndex;
    const next =
      event.key === "ArrowRight" ? Math.min(last, current + 1)
      : event.key === "ArrowLeft" ? Math.max(0, current - 1)
      : event.key === "Home" ? 0
      : event.key === "End" ? last
      : null;
    if (next !== null) {
      event.preventDefault();
      setActive(next);
    }
  }

  return (
    <figure className="min-w-0">
      <figcaption className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div>
          <h2 className="heading">When sewing finishes</h2>
          <p className="text-sm text-muted">
            Share of the {count(runs)} futures that finish on each working day. Point at a day to read it.
          </p>
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-muted" aria-label="Legend">
          <li className="flex items-center gap-2"><span className="size-2.5 bg-used" />In time</li>
          <li className="flex items-center gap-2"><span className="size-2.5 bg-alert" />Late</li>
          <li className="flex items-center gap-2"><span className="h-3 border-l-[1.5px] border-dashed border-ink" />Sew-by day</li>
        </ul>
      </figcaption>

      {shown && (
        <div className="mt-5 min-h-[3.25rem] text-[15px]" aria-live="polite">
          <p>
            <span className="font-medium">{dayLabel(shown.day)}</span>
            <span className={shown.late ? "text-alert-ink" : "text-muted"}>{shown.late ? " · late" : " · in time"}</span>
          </p>
          <p className="text-muted">
            {count(shown.runs)} {shown.runs === 1 ? "future finishes" : "futures finish"} sewing this day ({chance(shown.share)}). By its end, {chance(shown.doneBy)} have finished.
          </p>
        </div>
      )}

      <div className="mt-10 max-w-[56rem]">
        <div
          className="relative h-[200px] sm:h-[240px]"
          tabIndex={0}
          role="group"
          aria-label={`When sewing finishes, ${rows.length} working days from ${dayLabel(first.day)}. Use the arrow keys to read each day.`}
          onKeyDown={onKeyDown}
          onMouseLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
        >
          {/* Scale: solid hairlines, one shade off the paper */}
          {ticks.map((tick) => (
            <div key={tick} className="absolute inset-x-0 flex items-center" style={{ bottom: pct(tick) }}>
              <span className="w-10 shrink-0 translate-y-1/2 font-mono text-[11px] text-muted tabular-nums">{percent(tick)}</span>
              <span className="h-px flex-1 bg-grid" />
            </div>
          ))}

          <div className="absolute inset-y-0 right-0 left-10">
            {/* Columns: the whole slot is the target, the column is at most 24px wide */}
            <div className="absolute inset-0 flex items-end gap-[2px]">
              {rows.map((r, i) => {
                const dimmed = active !== null && active !== i;
                return (
                  <div
                    key={r.day}
                    className="flex h-full min-w-0 flex-1 items-end justify-center transition-opacity duration-150"
                    style={{ opacity: dimmed ? 0.35 : 1 }}
                    onMouseEnter={() => setActive(i)}
                  >
                    <div
                      className={`w-full max-w-6 rounded-t-[4px] transition-[height] duration-500 ease-out ${r.late ? "bg-alert" : "bg-used"}`}
                      style={{ height: r.runs > 0 ? pct(r.share) : 0 }}
                    />
                  </div>
                );
              })}
            </div>

            {/* The sew-by day: everything right of this line finishes too late to pack and ship */}
            <div className="pointer-events-none absolute inset-y-0 transition-[left] duration-500 ease-out" style={{ left: markerLeft }}>
              <div className="h-full border-l-[1.5px] border-dashed border-ink" />
              <span
                className={`absolute bottom-full mb-1 px-2 text-[13px] font-semibold whitespace-nowrap ${markerOnRight ? "right-0" : "left-0"}`}
              >
                Sew by {dayLabel(sewBy)}
              </span>
            </div>
          </div>
        </div>

        {/* Days: weekday over date, the month where it starts or changes */}
        <div className="mt-2 flex gap-[2px] pl-10 text-center font-mono text-[11px] leading-tight text-muted" aria-hidden="true">
          {rows.map((r, i) => {
            const show = i % labelEvery === 0;
            const before = rows[i - 1];
            const newMonth = !before || monthOf(r.day) !== monthOf(before.day);
            return (
              <div key={r.day} className={`min-w-0 flex-1 ${i === shownIndex ? "text-ink" : ""}`}>
                {show && (
                  <>
                    <div>{weekday(r.day)}</div>
                    <div>{Number(r.day.slice(8))}</div>
                    {newMonth && <div>{monthOf(r.day)}</div>}
                  </>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {notFinished > 0 && (
        <p className="mt-4 text-[13px] text-muted">
          {count(notFinished)} futures don't finish within a year, so they aren't shown.
        </p>
      )}

      <details className="mt-6 text-sm">
        <summary className="hit inline cursor-pointer list-none text-muted underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink [&::-webkit-details-marker]:hidden">
          Every day as a table
        </summary>
        <div className="mt-4 max-h-96 max-w-xl overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-ground text-[13px] text-muted">
              <tr className="border-b border-ink">
                <th className="py-2 pr-4 font-normal">Day</th>
                <th className="py-2 pr-4 text-right font-normal">Futures finishing</th>
                <th className="py-2 pr-4 text-right font-normal">Finished by then</th>
                <th className="py-2 font-normal">In time?</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.day} className="border-b border-hairline">
                  <td className="py-2 pr-4">{dayLabel(r.day)}</td>
                  <td className="py-2 pr-4 text-right tabular-nums">{count(r.runs)}</td>
                  <td className="py-2 pr-4 text-right tabular-nums">{chance(r.doneBy)}</td>
                  <td className={`py-2 ${r.late ? "text-alert-ink" : "text-muted"}`}>{r.late ? "Late" : "In time"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
