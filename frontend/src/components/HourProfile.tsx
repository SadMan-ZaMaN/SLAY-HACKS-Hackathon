import { useState, type KeyboardEvent } from "react";
import type { HourAnalysis } from "../api/types";
import { joinNames, perHour } from "../lib/format";

interface Props {
  hour: HourAnalysis;
  workerName: (id: string) => string;
}

type Step = HourAnalysis["steps"][number];

const ticksUpTo = (max: number) => Array.from({ length: Math.floor(max / 100) + 1 }, (_, i) => i * 100);

/**
 * One counted hour, drawn like the morning's line profile: one column per step,
 * in sewing order. The solid part is what the step made; the dashed outline above
 * it reaches what the plan said it could make. The level line is the target.
 */
export function HourProfile({ hour, workerName }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const steps = hour.steps;
  const slowest = steps.findIndex((s) => s.operation_id === hour.bottleneck_operation_id);
  // Chalk red only when something is wrong: the slowest step held the line below its target.
  const slowestHeldBack = (steps[slowest]?.made ?? Infinity) < hour.target - 0.5;
  const yMax = Math.max(100, Math.ceil(Math.max(hour.target, ...steps.map((s) => Math.max(s.capacity, s.made ?? 0))) / 50) * 50);
  const pct = (value: number) => `${(Math.max(0, value) / yMax) * 100}%`;
  const shownIndex = active ?? (slowest >= 0 ? slowest : 0);
  const shown = steps[shownIndex];

  function onKeyDown(event: KeyboardEvent) {
    const last = steps.length - 1;
    const current = shownIndex;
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
          <h3 className="heading">{hour.label}, step by step</h3>
          <p className="text-sm text-muted">Point at a column to read it.</p>
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-muted" aria-label="Legend">
          <li className="flex items-center gap-2"><span className="size-2.5 bg-used" />Made</li>
          <li className="flex items-center gap-2"><span className="size-2.5 border-[1.5px] border-dashed border-spare-line" />Could have made</li>
          {slowestHeldBack && <li className="flex items-center gap-2"><span className="size-2.5 bg-alert" />Slowest this hour</li>}
        </ul>
      </figcaption>

      {shown && (
        <Readout step={shown} isSlowest={shownIndex === slowest} heldBack={shownIndex === slowest && slowestHeldBack} target={hour.target} workerName={workerName} />
      )}

      <div
        className="relative mt-6 h-[220px] sm:h-[280px] lg:h-[320px]"
        tabIndex={0}
        role="group"
        aria-label={`${hour.label}, ${steps.length} steps. Target ${perHour(hour.target)} an hour. Use the arrow keys to read each step.`}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
      >
        {ticksUpTo(yMax).map((tick) => (
          <div key={tick} className="absolute inset-x-0 flex items-center" style={{ bottom: pct(tick) }}>
            <span className="w-10 shrink-0 translate-y-1/2 font-mono text-[11px] text-muted">{tick}</span>
            <span className="h-px flex-1 bg-grid" />
          </div>
        ))}

        <div className="absolute inset-y-0 right-0 left-10 flex items-end justify-between gap-[2px] sm:gap-[3px]">
          {steps.map((step, i) => {
            const made = step.made ?? 0;
            const short = Math.max(0, step.capacity - made);
            const dimmed = active !== null && active !== i;
            return (
              <div
                key={step.operation_id}
                className="flex h-full max-w-8 min-w-0 flex-1 flex-col justify-end transition-opacity duration-150"
                style={{ opacity: dimmed ? 0.35 : 1 }}
                onMouseEnter={() => setActive(i)}
              >
                <div
                  className={short > 0.5 ? "border-[1.5px] border-b-0 border-dashed border-spare-line" : ""}
                  style={{ height: pct(short) }}
                />
                <div className={i === slowest && slowestHeldBack ? "bg-alert" : "bg-used"} style={{ height: pct(made) }} />
                {step.made === null && <div className="h-px bg-muted" />}
              </div>
            );
          })}
        </div>

        <div className="pointer-events-none absolute right-0 left-10" style={{ bottom: pct(hour.target) }}>
          <div className="border-t-[1.5px] border-dashed border-ink" />
          <span className="absolute right-0 bottom-1.5 bg-ground px-2 text-[15px] font-semibold whitespace-nowrap">
            Target {perHour(hour.target)} an hour
          </span>
        </div>
      </div>

      <div className="mt-2.5 flex justify-between pl-10 text-xs text-muted">
        <span>Step 1, start of line</span>
        <span>Step {steps.length}, end of line</span>
      </div>

      <details className="mt-6 text-sm">
        <summary className="inline cursor-pointer list-none text-muted underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink [&::-webkit-details-marker]:hidden">
          Every step as a table
        </summary>
        <div className="mt-4 max-h-96 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-ground text-[13px] text-muted">
              <tr className="border-b border-ink">
                <th className="py-2 pr-4 font-normal">Step</th>
                <th className="py-2 pr-4 font-normal">Job</th>
                <th className="py-2 pr-4 text-right font-normal">Made</th>
                <th className="py-2 text-right font-normal">Could make</th>
              </tr>
            </thead>
            <tbody>
              {steps.map((step, i) => (
                <tr key={step.operation_id} className="border-b border-hairline">
                  <td className="py-2 pr-4 tabular-nums text-muted">{step.operation_id}</td>
                  <td className="py-2 pr-4">
                    {step.name}
                    {i === slowest && <span className={`ml-2 text-[13px] font-medium ${slowestHeldBack ? "text-alert-ink" : "text-muted"}`}>slowest</span>}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">{step.made ?? "–"}</td>
                  <td className="py-2 text-right tabular-nums text-muted">{perHour(step.capacity)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

function Readout({
  step,
  isSlowest,
  heldBack,
  target,
  workerName,
}: {
  step: Step;
  isSlowest: boolean;
  heldBack: boolean;
  target: number;
  workerName: (id: string) => string;
}) {
  const people = joinNames(step.worker_ids.map(workerName));
  let detail: string;
  if (step.made === null) detail = "No number for this hour.";
  else if (heldBack) detail = `Made ${step.made}, the fewest of any step, so the steps after it waited. The plan said it could make ${perHour(step.capacity)}.`;
  else if (isSlowest) detail = `Made ${step.made}, the fewest of any step, and still enough for the target.`;
  else if (step.made >= target - 0.5) detail = `Made ${step.made}, enough for the target. The plan said it could make ${perHour(step.capacity)}.`;
  else detail = `Made ${step.made}. The plan said it could make ${perHour(step.capacity)}.`;

  return (
    <div className="mt-5 min-h-[3.25rem] text-[15px]" aria-live="polite">
      <p>
        <span className="tabular-nums text-muted">Step {step.operation_id}</span>{" "}
        <span className={`font-medium ${heldBack ? "text-alert-ink" : ""}`}>{step.name}</span>
      </p>
      <p className="text-muted">
        {detail}
        {people && ` Worked by ${people}.`}
      </p>
    </div>
  );
}
