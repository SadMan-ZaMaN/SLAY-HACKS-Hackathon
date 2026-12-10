import type { PlanResponse } from "../api/types";
import { perHour, plural } from "../lib/format";

export type PlanView = "usual_full_line" | "usual_after_absence" | "quick_fix" | "optimized";

export function metricsFor(response: PlanResponse, view: PlanView) {
  if (view === "quick_fix") return response.quick_fix.metrics;
  if (view === "optimized") return response.optimized.metrics;
  return response[view];
}

interface Props {
  response: PlanResponse;
  absentCount: number;
  view: PlanView;
  onSelect: (view: PlanView) => void;
}

/** Borders for a row of figures: 2 across on a phone, 4 on a wide screen. */
export const FIGURE_CELLS = [
  "pr-4 lg:pr-6",
  "border-l border-hairline pl-4 lg:px-6",
  "border-t border-hairline pr-4 lg:border-t-0 lg:border-l lg:px-6",
  "border-t border-l border-hairline pl-4 lg:border-t-0 lg:pl-6",
];

/**
 * Four ways the day could go, side by side like columns in a printed report.
 * Each figure is also a tab: choosing one shows that plan on the line below.
 * The chosen figure is underlined; hovering another hints the underline.
 */
export function OutputComparison({ response, absentCount, view, onSelect }: Props) {
  const rows: { key: PlanView; label: string; note: string; value: number }[] = [
    { key: "usual_full_line", label: "Normal day", note: "Everyone in, usual seats", value: response.usual_full_line.output_per_hour },
    {
      key: "usual_after_absence",
      label: "If nobody moves",
      note: `${absentCount} absent, usual seats`,
      value: response.usual_after_absence.output_per_hour,
    },
    {
      key: "quick_fix",
      label: "Quick fix",
      note: `Fill each gap, ${plural(response.quick_fix.moves.length, "move")}`,
      value: response.quick_fix.metrics.output_per_hour,
    },
    { key: "optimized", label: "This plan", note: plural(response.optimized.moves.length, "move"), value: response.optimized.metrics.output_per_hour },
  ];

  return (
    <div role="group" aria-label="Shirts an hour under each plan. Choose one to see it on the line below." className="grid grid-cols-2 border-t border-ink lg:grid-cols-4">
      {rows.map((row, i) => {
        const selected = row.key === view;
        const stops = row.value === 0;
        return (
          <button
            key={row.key}
            type="button"
            aria-pressed={selected}
            onClick={() => onSelect(row.key)}
            className={`group min-w-0 cursor-pointer py-4 text-left lg:py-5 ${FIGURE_CELLS[i]}`}
          >
            <span className={`block text-[15px] ${selected ? "font-semibold text-ink" : "text-muted"}`}>{row.label}</span>
            <span className="mt-2 flex items-baseline gap-1">
              <span
                className={`font-mono text-[34px] leading-none font-medium tracking-[-0.05em] decoration-2 underline-offset-[10px] transition-[text-decoration-color] lg:text-[42px] ${
                  stops ? "text-alert-ink" : ""
                } ${selected ? "underline decoration-current" : "underline decoration-transparent group-hover:decoration-hairline"}`}
              >
                {perHour(row.value)}
              </span>
              <span className="text-sm text-muted">/hr</span>
            </span>
            <span className={`mt-3 block truncate text-[13px] ${stops ? "text-alert-ink" : "text-muted"}`}>
              {stops ? "The line stops" : row.note}
            </span>
          </button>
        );
      })}
    </div>
  );
}
