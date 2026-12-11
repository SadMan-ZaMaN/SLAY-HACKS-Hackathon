import type { PlanResponse } from "../api/types";
import { perHour, plural } from "../lib/format";
import { useText } from "../lib/i18n";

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

const EN = {
  normalDay: "Normal day",
  everyoneIn: "Everyone in, usual seats",
  ifNobodyMoves: "If nobody moves",
  absent: (n: number) => `${n} absent, usual seats`,
  quickFix: "Quick fix",
  fillGaps: (moves: number) => `Fill each gap, ${plural(moves, "move")}`,
  thisPlan: "This plan",
  moves: (n: number) => plural(n, "move"),
  groupLabel: "Shirts an hour under each plan. Choose one to see it on the line below.",
  perHour: "/hr",
  stops: "The line stops",
};

const BN: typeof EN = {
  normalDay: "সাধারণ দিন",
  everyoneIn: "সবাই উপস্থিত, নিয়মিত জায়গায়",
  ifNobodyMoves: "কাউকে না সরালে",
  absent: (n: number) => `${n} জন অনুপস্থিত, নিয়মিত জায়গায়`,
  quickFix: "চটজলদি সমাধান",
  fillGaps: (moves: number) => `প্রতিটি ফাঁক ভরাট, ${moves}টি বদল`,
  thisPlan: "এই প্ল্যান",
  moves: (n: number) => `${n}টি বদল`,
  groupLabel: "প্রতিটি প্ল্যানে ঘণ্টায় কত শার্ট। নিচের লাইনে দেখতে একটি বেছে নিন।",
  perHour: "/ঘণ্টা",
  stops: "লাইন থেমে যায়",
};

const TEXT = { en: EN, bn: BN };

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
  const t = useText(TEXT);
  const rows: { key: PlanView; label: string; note: string; value: number }[] = [
    { key: "usual_full_line", label: t.normalDay, note: t.everyoneIn, value: response.usual_full_line.output_per_hour },
    {
      key: "usual_after_absence",
      label: t.ifNobodyMoves,
      note: t.absent(absentCount),
      value: response.usual_after_absence.output_per_hour,
    },
    {
      key: "quick_fix",
      label: t.quickFix,
      note: t.fillGaps(response.quick_fix.moves.length),
      value: response.quick_fix.metrics.output_per_hour,
    },
    { key: "optimized", label: t.thisPlan, note: t.moves(response.optimized.moves.length), value: response.optimized.metrics.output_per_hour },
  ];

  return (
    <div role="group" aria-label={t.groupLabel} className="grid grid-cols-2 border-t border-ink lg:grid-cols-4">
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
              <span className="text-sm text-muted">{t.perHour}</span>
            </span>
            <span className={`mt-3 block text-[13px] leading-snug ${stops ? "text-alert-ink" : "text-muted"}`}>
              {stops ? t.stops : row.note}
            </span>
          </button>
        );
      })}
    </div>
  );
}
