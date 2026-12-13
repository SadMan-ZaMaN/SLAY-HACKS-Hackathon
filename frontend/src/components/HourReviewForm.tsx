import { useRef, useState } from "react";
import { ApiError } from "../api/client";
import type { LinePlan, ReviewCell, Style } from "../api/types";
import { joinNames, perHour, plural } from "../lib/format";
import { useLang } from "../lib/i18n";

/** One step's line in the form. */
export interface DraftRow {
  operationId: number;
  /** What's in the input box. */
  value: string;
  /** What the sheet reader read, or null when the number is typed in. */
  readAs: number | null;
  reasons: ReviewCell["reasons"];
  /** What the step can make in an hour, for the "too high" message. */
  capacity: number | null;
  /** The step's boxes as photographed (a data URL), or null when typed in. */
  picture: string | null;
}

/** One hour's numbers, waiting to be checked and saved. */
export interface HourDraft {
  hour: number;
  label: string;
  source: "photo" | "typed";
  rows: DraftRow[];
  /** A power cut, a breakdown...: saved, but no speeds are learned from it. */
  unusual: boolean;
}

interface Props {
  draft: HourDraft;
  /** Which of the photo's new hours this is ("1 of 2"), or null when it had only one. */
  position: { index: number; of: number } | null;
  style: Style;
  /** The plan in force that hour, to show who works on each step. */
  plan: LinePlan;
  workerName: (id: string) => string;
  onSave: (draft: HourDraft) => Promise<void>;
  onCancel: () => void;
}

const isValid = (value: string) => value === "" || /^\d{1,3}$/.test(value);

type Reason = DraftRow["reasons"][number];

const EN = {
  reasons: {
    unsure: () => "Unsure of a digit",
    faint: () => "Faint writing",
    gap: () => "A box is skipped",
    too_high: (capacity: number | null) =>
      capacity === null ? "Higher than this step can make" : `More than this step can make (about ${perHour(capacity)} an hour)`,
    missing: () => "No number",
  } satisfies Record<Reason, (capacity: number | null) => string>,
  badNumber: (step: number) => `Step ${step}: use a whole number from 0 to 999.`,
  typeOne: "Type at least one number.",
  cantSave: "Couldn't save. Try again.",
  introTyped: "Copy each step's number from the sheet. Leave a step empty if it has none.",
  introFlagged: (n: number) => `${plural(n, "number")} marked in red. Compare each with its picture and fix it if it's wrong, then save.`,
  introClean: "Nothing looks doubtful. Glance down the pictures, then save.",
  check: "Check the numbers",
  type: "Type the numbers",
  position: (index: number, of: number) => ` · Hour ${index} of ${of}`,
  stepName: (id: number) => `Step ${id}`,
  readAs: (value: number | null) => `read as ${value}`,
  handwriting: (step: number) => `Handwriting for step ${step}`,
  pieces: (step: number, name: string) => `Pieces for step ${step}, ${name}`,
  unusual: "Something unusual happened this hour",
  unusualNote: "A power cut, a breakdown, a late start. The numbers are still saved, but the app won't learn anyone's speed from them.",
  saving: "Saving…",
  save: (label: string) => `Save ${label}`,
  back: "Back",
  emptySteps: (n: number) => `${plural(n, "step")} without a number won't be saved.`,
  allSteps: (n: number) => `All ${n} steps have a number.`,
};

const BN: typeof EN = {
  reasons: {
    unsure: () => "একটি অঙ্ক নিয়ে সন্দেহ",
    faint: () => "লেখা অস্পষ্ট",
    gap: () => "একটি ঘর বাদ পড়েছে",
    too_high: (capacity: number | null) =>
      capacity === null ? "এই ধাপ যত বানাতে পারে তার চেয়ে বেশি" : `এই ধাপ যত বানাতে পারে তার চেয়ে বেশি (ঘণ্টায় প্রায় ${perHour(capacity)}টি)`,
    missing: () => "সংখ্যা নেই",
  },
  badNumber: (step: number) => `ধাপ ${step}: 0 থেকে 999-এর মধ্যে একটি পূর্ণ সংখ্যা লিখুন।`,
  typeOne: "অন্তত একটি সংখ্যা লিখুন।",
  cantSave: "সেভ করা গেল না। আবার চেষ্টা করুন।",
  introTyped: "শিট থেকে প্রতিটি ধাপের সংখ্যা তুলে লিখুন। কোনো ধাপের সংখ্যা না থাকলে ঘরটি খালি রাখুন।",
  introFlagged: (n: number) => `${n}টি সংখ্যা লাল দিয়ে চিহ্নিত। প্রতিটি তার ছবির সাথে মিলিয়ে দেখুন, ভুল হলে ঠিক করুন, তারপর সেভ করুন।`,
  introClean: "কিছুই সন্দেহজনক মনে হচ্ছে না। ছবিগুলোতে একবার চোখ বুলিয়ে সেভ করুন।",
  check: "সংখ্যা মিলিয়ে নিন",
  type: "সংখ্যা লিখুন",
  position: (index: number, of: number) => ` · ${of}টি ঘণ্টার ${index} নম্বর`,
  stepName: (id: number) => `ধাপ ${id}`,
  readAs: (value: number | null) => `পড়া হয়েছিল ${value}`,
  handwriting: (step: number) => `ধাপ ${step}-এর হাতের লেখা`,
  pieces: (step: number, name: string) => `ধাপ ${step}-এর পিস, ${name}`,
  unusual: "এই ঘণ্টায় অস্বাভাবিক কিছু ঘটেছে",
  unusualNote: "বিদ্যুৎ চলে যাওয়া, মেশিন নষ্ট, দেরিতে শুরু। সংখ্যাগুলো তবু সেভ হবে, কিন্তু অ্যাপ এগুলো থেকে কারো গতি শিখবে না।",
  saving: "সেভ হচ্ছে…",
  save: (label: string) => `${label} সেভ করুন`,
  back: "ফিরে যান",
  emptySteps: (n: number) => `সংখ্যা ছাড়া ${n}টি ধাপ সেভ হবে না।`,
  allSteps: (n: number) => `${n}টি ধাপেরই সংখ্যা আছে।`,
};

const TEXT = { en: EN, bn: BN };

/**
 * The supervisor checks one hour before it's saved: every step's number, its
 * handwriting beside it, and the doubtful ones marked. Nothing is saved until
 * they press Save. The person decides; the reader only suggests.
 */
export function HourReviewForm({ draft, position, style, plan, workerName, onSave, onCancel }: Props) {
  const lang = useLang();
  const t = TEXT[lang];
  const [rows, setRows] = useState(draft.rows);
  const [unusual, setUnusual] = useState(draft.unusual);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const inputs = useRef<(HTMLInputElement | null)[]>([]);

  const fromPhoto = draft.source === "photo" && draft.rows.some((r) => r.picture !== null);
  const flagged = rows.filter((r) => r.reasons.length > 0).length;
  const empty = rows.filter((r) => r.value.trim() === "").length;
  const workersOn = (opId: number) =>
    Object.entries(plan.allocations)
      .filter(([, jobs]) => String(opId) in jobs)
      .map(([id]) => workerName(id));

  function update(index: number, value: string) {
    setRows((previous) => previous.map((row, i) => (i === index ? { ...row, value } : row)));
    setProblem(null);
  }

  async function save() {
    const bad = rows.findIndex((r) => !isValid(r.value.trim()));
    if (bad >= 0) {
      setProblem(t.badNumber(rows[bad]?.operationId ?? 0));
      inputs.current[bad]?.focus();
      return;
    }
    if (empty === rows.length) {
      setProblem(t.typeOne);
      inputs.current[0]?.focus();
      return;
    }
    setSaving(true);
    try {
      await onSave({ ...draft, rows, unusual });
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : t.cantSave);
      setSaving(false);
    }
  }

  let intro: string;
  if (!fromPhoto) intro = t.introTyped;
  else if (flagged > 0) intro = t.introFlagged(flagged);
  else intro = t.introClean;

  return (
    <section aria-labelledby="review-title" className="max-w-3xl">
      <p className="label-mono text-muted">
        {fromPhoto ? t.check : t.type}
        {position && <span>{t.position(position.index, position.of)}</span>}
      </p>
      <h1 id="review-title" className="mt-4 font-mono text-[clamp(3.5rem,9vw,5.5rem)] leading-[0.9] font-medium tracking-[-0.06em]">
        {draft.label}
      </h1>
      <p className={`mt-6 max-w-[52ch] text-lg ${flagged > 0 && fromPhoto ? "" : "text-muted"}`}>{intro}</p>

      <ol className="mt-8 border-t border-ink">
        {rows.map((row, i) => {
          const op = style.operations.find((o) => o.id === row.operationId);
          const workers = workersOn(row.operationId);
          const value = row.value.trim();
          const changed = row.readAs !== null && value !== String(row.readAs);
          const isFlagged = row.reasons.length > 0;
          return (
            <li
              key={row.operationId}
              className={`grid grid-cols-[1.75rem_minmax(0,1fr)_auto_auto] items-center gap-x-3 border-b border-l-2 border-b-hairline py-2.5 pr-1 pl-2.5 sm:grid-cols-[2.25rem_minmax(0,1fr)_auto_auto] sm:gap-x-4 ${
                isFlagged ? "border-l-alert" : "border-l-transparent"
              }`}
            >
              <span className="font-mono text-[13px] text-muted" aria-hidden="true">
                {row.operationId}
              </span>
              <div className="min-w-0">
                <p className="truncate text-[15px] leading-snug font-medium">{op?.name ?? t.stepName(row.operationId)}</p>
                {workers.length > 0 && <p className="truncate text-[13px] text-muted">{joinNames(workers, lang)}</p>}
                {(isFlagged || changed) && (
                  <p className="text-[13px] leading-snug">
                    {isFlagged && <span className="text-alert-ink">{row.reasons.map((r) => t.reasons[r](row.capacity)).join(" · ")}</span>}
                    {isFlagged && changed && <span className="text-muted"> · </span>}
                    {changed && <span className="text-muted">{t.readAs(row.readAs)}</span>}
                  </p>
                )}
              </div>
              {row.picture ? (
                <img
                  src={row.picture}
                  alt={t.handwriting(row.operationId)}
                  className="h-10 w-auto max-w-none border border-hairline"
                />
              ) : (
                <span />
              )}
              <input
                ref={(element) => {
                  inputs.current[i] = element;
                }}
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={3}
                autoComplete="off"
                enterKeyHint={i === rows.length - 1 ? "done" : "next"}
                aria-label={t.pieces(row.operationId, op?.name ?? "")}
                aria-invalid={!isValid(value)}
                value={row.value}
                onChange={(e) => update(i, e.target.value.replace(/\s/g, ""))}
                onFocus={(e) => e.target.select()}
                onKeyDown={(e) => {
                  if (e.key !== "Enter") return;
                  e.preventDefault();
                  inputs.current[i + 1]?.focus();
                }}
                className="h-11 w-[4.25rem] border border-field bg-ground px-2 text-right font-mono text-[17px] tabular-nums focus:border-ink focus:outline-none aria-[invalid=true]:border-alert"
              />
            </li>
          );
        })}
      </ol>

      <label className="mt-6 flex max-w-[52ch] cursor-pointer items-start gap-3 border border-hairline bg-ground px-4 py-3 hover:bg-wash">
        <input
          type="checkbox"
          checked={unusual}
          onChange={(e) => setUnusual(e.target.checked)}
          className="mt-0.5 size-5 shrink-0 cursor-pointer accent-ink"
        />
        <span>
          <span className="block text-[15px] font-medium">{t.unusual}</span>
          <span className="mt-0.5 block text-[13px] leading-snug text-muted">{t.unusualNote}</span>
        </span>
      </label>

      {/* Stays in view at the bottom of a phone screen while scrolling the 33 steps */}
      <div data-bottom-bar className="sticky bottom-0 z-10 -mx-5 mt-6 border-t border-hairline bg-ground/95 px-5 py-4 backdrop-blur sm:mx-0 sm:px-0">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={save}
            disabled={saving}
            className="cursor-pointer bg-ink px-5 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-50"
          >
            {saving ? t.saving : t.save(draft.label)}
          </button>
          <button
            type="button"
            onClick={onCancel}
            disabled={saving}
            className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50"
          >
            {t.back}
          </button>
        </div>
        <p className="mt-2 text-[13px] text-muted" aria-live="polite">
          {problem ? (
            <span className="text-alert-ink">{problem}</span>
          ) : empty > 0 ? (
            t.emptySteps(empty)
          ) : (
            t.allSteps(rows.length)
          )}
        </p>
      </div>
    </section>
  );
}
