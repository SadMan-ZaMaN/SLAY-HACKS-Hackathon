import { useState, type KeyboardEvent } from "react";
import type { OperationCapacity, PlanMetrics, Style } from "../api/types";
import { joinNames, perHour } from "../lib/format";
import { MACHINE_NAMES } from "../lib/machines";

interface Props {
  title: string;
  metrics: PlanMetrics;
  style: Style;
  workerName: (id: string) => string;
  /** Top of the scale, shared by every plan so switching plans compares like with like. */
  yMax: number;
}

const ticksUpTo = (max: number) => Array.from({ length: Math.floor(max / 100) + 1 }, (_, i) => i * 100);

/**
 * The sewing line as a picture: one column per step, in sewing order.
 * Each column is as tall as what that step can make in an hour. The level line
 * is what the whole line makes, set by the shortest column. Everything above the
 * line is spare capacity: people who will wait for work.
 */
export function LineProfile({ title, metrics, style, workerName, yMax }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const caps = metrics.capacities;
  const output = metrics.output_per_hour;
  const bottleneck = caps.findIndex((c) => c.operation_id === metrics.bottleneck_operation_id);
  const shownIndex = active ?? bottleneck;
  const shown = caps[shownIndex];
  const pct = (value: number) => `${(Math.max(0, value) / yMax) * 100}%`;

  function onKeyDown(event: KeyboardEvent) {
    const last = caps.length - 1;
    const current = active ?? bottleneck;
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
          <h2 className="heading">{title}</h2>
          <p className="text-sm text-muted">Choose a figure above to compare plans. Point at a column to read it.</p>
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-muted" aria-label="Legend">
          <li className="flex items-center gap-2"><span className="size-2.5 bg-used" />Used by the line</li>
          <li className="flex items-center gap-2"><span className="size-2.5 border-[1.5px] border-dashed border-spare-line" />Spare</li>
          <li className="flex items-center gap-2"><span className="size-2.5 bg-alert" />Slowest step</li>
        </ul>
      </figcaption>

      {shown && <Readout cap={shown} output={output} isBottleneck={shownIndex === bottleneck} style={style} workerName={workerName} />}

      <div
        className="relative mt-6 h-[240px] sm:h-[300px] lg:h-[380px]"
        tabIndex={0}
        role="group"
        aria-label={`${title}. ${caps.length} steps. The line makes ${perHour(output)} an hour. Use the arrow keys to read each step.`}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
      >
        {/* Scale */}
        {ticksUpTo(yMax).map((tick) => (
          <div key={tick} className="absolute inset-x-0 flex items-center" style={{ bottom: pct(tick) }}>
            <span className="w-10 shrink-0 translate-y-1/2 font-mono text-[11px] text-muted">{tick}</span>
            <span className="h-px flex-1 bg-grid" />
          </div>
        ))}

        {/* Tape-measure scale: a short tick every 10 shirts, a longer one every 50 */}
        <div
          aria-hidden="true"
          className="absolute inset-y-0 left-7 w-3"
          style={{
            backgroundImage: [50, 10]
              .map((step) => `repeating-linear-gradient(to top, var(--color-muted) 0 1px, transparent 1px calc(100% / ${yMax / step}))`)
              .join(", "),
            backgroundSize: "12px 100%, 6px 100%",
            backgroundPosition: "right, right",
            backgroundRepeat: "no-repeat",
          }}
        />

        {/* Columns. Spare capacity is drawn as a dashed outline, like a pattern piece. */}
        <div className="absolute inset-y-0 right-0 left-10 flex items-end justify-between gap-[2px] sm:gap-[3px]">
          {caps.map((cap, i) => {
            const isBottleneck = i === bottleneck;
            const used = Math.min(cap.capacity, output);
            const spare = cap.capacity - used;
            const dimmed = active !== null && active !== i;
            return (
              <div
                key={cap.operation_id}
                className="flex h-full max-w-8 min-w-0 flex-1 flex-col justify-end transition-opacity duration-150"
                style={{ opacity: dimmed ? 0.35 : 1 }}
                onMouseEnter={() => setActive(i)}
              >
                <div
                  className={`transition-[height] duration-500 ease-out ${spare > 0.5 ? "border-[1.5px] border-b-0 border-dashed border-spare-line" : ""}`}
                  style={{ height: pct(spare) }}
                />
                <div
                  className={`transition-[height] duration-500 ease-out ${isBottleneck ? "bg-alert" : "bg-used"}`}
                  style={{ height: pct(used) }}
                />
                {cap.capacity === 0 && <div className="h-1 bg-alert" />}
              </div>
            );
          })}
        </div>

        {/* Level line: what the whole line makes */}
        <div className="pointer-events-none absolute right-0 left-10 transition-[bottom] duration-500 ease-out" style={{ bottom: pct(output) }}>
          <div className="border-t-[1.5px] border-dashed border-ink" />
          <span className="absolute right-0 bottom-1.5 bg-ground px-2 text-[15px] font-semibold whitespace-nowrap">
            Line makes {perHour(output)} an hour
          </span>
        </div>
      </div>

      <div className="mt-2.5 flex justify-between pl-10 text-xs text-muted">
        <span>Step 1, start of line</span>
        <span>Step {caps.length}, end of line</span>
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
                <th className="py-2 pr-4 font-normal">People</th>
                <th className="py-2 text-right font-normal">Per hour</th>
              </tr>
            </thead>
            <tbody>
              {caps.map((cap, i) => (
                <tr key={cap.operation_id} className="border-b border-hairline">
                  <td className="py-2 pr-4 tabular-nums text-muted">{cap.operation_id}</td>
                  <td className="py-2 pr-4">
                    {cap.name}
                    {i === bottleneck && <span className="ml-2 text-[13px] font-medium text-alert-ink">slowest</span>}
                  </td>
                  <td className="py-2 pr-4 text-muted">{joinNames(cap.worker_ids.map(workerName)) || "Nobody"}</td>
                  <td className="py-2 text-right tabular-nums">{perHour(cap.capacity)}</td>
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
  cap,
  output,
  isBottleneck,
  style,
  workerName,
}: {
  cap: OperationCapacity;
  output: number;
  isBottleneck: boolean;
  style: Style;
  workerName: (id: string) => string;
}) {
  const machine = style.operations.find((op) => op.id === cap.operation_id)?.machine;
  const people = joinNames(cap.worker_ids.map(workerName));
  let detail: string;
  if (cap.capacity === 0) {
    detail = "Nobody is on this step, so the whole line has stopped.";
  } else if (isBottleneck) {
    detail = `The slowest step, at ${perHour(cap.capacity)} an hour, so the whole line makes this much.`;
  } else {
    detail = `${perHour(cap.capacity)} an hour, ${perHour(cap.capacity - output)} more than the line needs.`;
  }

  return (
    <div className="mt-5 min-h-[3.25rem] text-[15px]" aria-live="polite">
      <p>
        <span className="tabular-nums text-muted">Step {cap.operation_id}</span>{" "}
        <span className={`font-medium ${isBottleneck ? "text-alert-ink" : ""}`}>{cap.name}</span>
        {machine && <span className="text-muted"> · {MACHINE_NAMES[machine] ?? machine}</span>}
      </p>
      <p className="text-muted">
        {detail}
        {people && ` Worked by ${people}.`}
      </p>
    </div>
  );
}
