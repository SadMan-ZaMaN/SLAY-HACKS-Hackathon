import type { Assumptions, Estimate } from "../api/types";
import { percent, perHour, plural } from "../lib/format";

/** Where a number came from: the line's own saved days, or a starting guess until there are some. */
function source(estimate: Estimate): string {
  const unit = estimate.unit === "days" ? "saved day" : "saved hour";
  if (estimate.evidence <= 0) return `A starting guess: no ${unit}s yet.`;
  const amount = Math.max(1, Math.round(estimate.evidence));
  return `Learned from ${plural(amount, unit)}, starting from a guess of ${percent(estimate.starting_guess)}.`;
}

/**
 * Everything the forecast assumes, in words, so a person can check it. Each number
 * says whether it's learned from this line or still a starting guess.
 */
export function AssumptionsList({ assumptions: a }: { assumptions: Assumptions }) {
  const rows: { label: string; value: string; note: string }[] = [
    {
      label: "With everyone in",
      value: `${perHour(a.full_line_per_hour)} an hour`,
      note: "The best plan for the whole line, at the speeds learned so far.",
    },
    { label: "Absent on a day", value: percent(a.absence_rate.value), note: source(a.absence_rate) },
    {
      label: "Who is absent",
      value: a.absence_measured ? "Measured" : "Not measured",
      note: a.absence_measured
        ? "The planner replanned the line for 300 groups of absent people: most absences cost little, a few people matter a lot."
        : `The line has changed since it was measured, so for now each absence counts as 1 in ${a.workers}.`,
    },
    {
      label: "Share of the plan made",
      value: percent(a.plan_made.value),
      note: `Give or take ${percent(a.plan_made_spread)} from day to day. ${source(a.plan_made)}`,
    },
    {
      label: "Hours lost",
      value: percent(a.lost_hour_rate.value),
      note: `To power cuts and breakdowns: the hours marked unusual. A lost hour still makes about ${percent(a.lost_hour_output.value)} of a normal hour. ${source(a.lost_hour_rate)}`,
    },
    {
      label: "An overtime hour makes",
      value: (a.overtime_output ?? []).map(percent).join(", then "),
      note: "Of a normal hour: tired people make less, and less again in the second hour. From a study of working hours (Pencavel, 2014).",
    },
  ];

  return (
    <details className="text-sm">
      <summary className="hit inline cursor-pointer list-none text-muted underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink [&::-webkit-details-marker]:hidden">
        What the forecast assumes
      </summary>
      <dl className="mt-4 max-w-3xl border-t border-ink">
        {rows.map((row) => (
          <div key={row.label} className="grid gap-x-6 border-b border-hairline py-3 sm:grid-cols-[12rem_9.5rem_minmax(0,1fr)]">
            <dt className="text-muted">{row.label}</dt>
            <dd className="font-mono text-[15px]">{row.value}</dd>
            <dd className="text-muted">{row.note}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
