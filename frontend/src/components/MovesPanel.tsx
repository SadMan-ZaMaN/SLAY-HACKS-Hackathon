import type { CSSProperties } from "react";
import type { Move, Style } from "../api/types";
import { percent, plural } from "../lib/format";
import { useLang, useText } from "../lib/i18n";
import { instructionsInWalkingOrder } from "../lib/moves";

interface Props {
  moves: Move[];
  style: Style;
  /** Moves the unlimited plan needs. The slider runs from 0 to this. */
  unlimitedMoves: number | null;
  maxMoves: number | null;
  onMaxMovesChange: (value: number | null) => void;
  /** People the supervisor refused to move, in the order they were kept. */
  kept: string[];
  workerName: (id: string) => string;
  /** A person's usual jobs in words, e.g. "Placket rolling". */
  usualJob: (id: string) => string;
  onKeep: (workerId: string) => void;
  onLetMove: (workerId: string) => void;
  loading: boolean;
}

const EN = {
  title: "Moves for today",
  recalculating: "Recalculating…",
  moves: (n: number) => plural(n, "move"),
  walkingOrder: "In walking order. Percentages are shares of each person's hour.",
  nobodyMoves: "Everyone stays in their usual seat.",
  usually: (jobs: string) => `usually ${jobs}`,
  and: " and ",
  spareToday: "spare today",
  dontMove: "Don't move",
  dontMoveWho: (name: string) => `Don't move ${name}`,
  usual: "usual",
  keptTitle: "Kept in place",
  keptNote: "Your choice. The plan works around them, and no change today will move them.",
  undo: "Undo",
  letMoveWho: (name: string) => `Let ${name} move again`,
  stepName: (id: number) => `Step ${id}`,
  sliderLabel: "Moves you're willing to make",
  noLimit: "No limit",
  upTo: (n: number) => `Up to ${n}`,
};

const BN: typeof EN = {
  title: "আজকের বদল",
  recalculating: "আবার হিসাব হচ্ছে…",
  moves: (n: number) => `${n}টি বদল`,
  walkingOrder: "লাইন ধরে হাঁটার ক্রমে। শতাংশ মানে প্রত্যেকের ঘণ্টার কত ভাগ।",
  nobodyMoves: "সবাই নিজের নিয়মিত জায়গায় থাকবেন।",
  usually: (jobs: string) => `সাধারণত ${jobs}`,
  and: " ও ",
  spareToday: "আজ ফাঁকা আছেন",
  dontMove: "সরাবেন না",
  dontMoveWho: (name: string) => `${name}-কে সরাবেন না`,
  usual: "নিয়মিত",
  keptTitle: "জায়গায় রাখা",
  keptNote: "আপনার সিদ্ধান্ত। প্ল্যান তাঁদের ঘিরেই সাজানো, আর আজকের কোনো বদলে তাঁরা সরবেন না।",
  undo: "ফিরিয়ে নিন",
  letMoveWho: (name: string) => `${name}-কে আবার সরাতে দিন`,
  stepName: (id: number) => `ধাপ ${id}`,
  sliderLabel: "কতগুলো বদল করতে রাজি",
  noLimit: "কোনো সীমা নেই",
  upTo: (n: number) => `সর্বোচ্চ ${n}টি`,
};

const TEXT = { en: EN, bn: BN };

const TEXT_BUTTON = "hit cursor-pointer text-[13px] underline decoration-hairline underline-offset-4 hover:decoration-current";

/**
 * What the supervisor tells each person, numbered in walking order so the
 * supervisor can walk the line once, from the first step to the last.
 * Any move can be refused ("Don't move"): the plan is made again around that
 * person, and they're listed as kept in place until the supervisor undoes it.
 */
export function MovesPanel(props: Props) {
  const { moves, style, unlimitedMoves, maxMoves, onMaxMovesChange, kept, workerName, usualJob, onKeep, onLetMove, loading } = props;
  const lang = useLang();
  const t = TEXT[lang];
  const opName = (id: number) => style.operations.find((op) => op.id === id)?.name ?? t.stepName(id);
  const instructions = instructionsInWalkingOrder(moves);

  return (
    <section aria-labelledby="moves-title" aria-busy={loading}>
      <div className="flex items-baseline justify-between gap-4">
        <h2 id="moves-title" className="heading">
          {t.title}
        </h2>
        <span className={`text-[13px] text-muted ${lang === "bn" ? "" : "font-mono"}`}>{loading ? t.recalculating : t.moves(moves.length)}</span>
      </div>
      <p className="mt-1 text-sm text-muted">{t.walkingOrder}</p>

      {unlimitedMoves !== null && unlimitedMoves > 0 && (
        <MovesSlider max={unlimitedMoves} value={maxMoves} onChange={onMaxMovesChange} />
      )}

      {instructions.length === 0 ? (
        <p className="mt-6 text-lg text-muted">{t.nobodyMoves}</p>
      ) : (
        <ol className={`transition-opacity duration-200 ${loading ? "opacity-50" : ""}`}>
          {instructions.map((m, i) => (
            <li key={m.workerId} className="grid grid-cols-[2.25rem_minmax(0,1fr)] items-baseline border-b border-hairline py-4">
              <span className="font-mono text-[18px] leading-none font-medium text-muted" aria-hidden="true">
                {i + 1}
              </span>
              <div className="min-w-0">
                <div className="flex items-baseline justify-between gap-4">
                  <p className="flex min-w-0 flex-wrap items-baseline gap-x-2.5">
                    <span className="font-semibold">{m.workerName}</span>
                    <span className="text-[13px] text-muted">
                      {m.usualJobs.length > 0 ? t.usually(m.usualJobs.map(opName).join(t.and)) : t.spareToday}
                    </span>
                  </p>
                  {m.usualJobs.length > 0 && (
                    <button type="button" onClick={() => onKeep(m.workerId)} className={`shrink-0 ${TEXT_BUTTON}`} aria-label={t.dontMoveWho(m.workerName)}>
                      {t.dontMove}
                    </button>
                  )}
                </div>
                <ul className="mt-1.5 space-y-0.5">
                  {m.jobs.map((job) => (
                    <li key={job.operationId} className={`flex items-baseline justify-between gap-4 text-[15px] ${job.isNew ? "" : "text-muted"}`}>
                      <span className="min-w-0">
                        {opName(job.operationId)}
                        {!job.isNew && <span className="ml-1.5 text-[13px]">{t.usual}</span>}
                      </span>
                      <span className="font-mono text-sm">{percent(job.share)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </li>
          ))}
        </ol>
      )}

      {kept.length > 0 && (
        <div className="mt-6">
          <p className="label-mono text-muted">{t.keptTitle}</p>
          <p className="mt-1 text-[13px] text-muted">{t.keptNote}</p>
          <ul className="mt-2">
            {kept.map((id) => (
              <li key={id} className="flex items-baseline justify-between gap-4 border-b border-hairline py-3">
                <p className="flex min-w-0 flex-wrap items-baseline gap-x-2.5">
                  <span className="font-semibold">{workerName(id)}</span>
                  <span className="text-[13px] text-muted">{usualJob(id)}</span>
                </p>
                <button type="button" onClick={() => onLetMove(id)} className={`shrink-0 ${TEXT_BUTTON}`} aria-label={t.letMoveWho(workerName(id))}>
                  {t.undo}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function MovesSlider({ max, value, onChange }: { max: number; value: number | null; onChange: (v: number | null) => void }) {
  const t = useText(TEXT);
  const position = value ?? max;
  const fill = `${(position / max) * 100}%`;
  return (
    <div className="mt-5 border-y border-hairline pt-4 pb-3">
      <div className="flex items-baseline justify-between gap-4 text-sm">
        <label htmlFor="max-moves">{t.sliderLabel}</label>
        <span className="tabular-nums text-muted">{value === null ? t.noLimit : t.upTo(value)}</span>
      </div>
      <input
        id="max-moves"
        type="range"
        className="range"
        min={0}
        max={max}
        step={1}
        value={position}
        style={{ "--fill": fill } as CSSProperties}
        onChange={(e) => {
          const next = Number(e.target.value);
          onChange(next >= max ? null : next);
        }}
      />
      <div className="-mt-1 flex justify-between text-xs tabular-nums text-muted">
        <span>0</span>
        <span>{max}</span>
      </div>
    </div>
  );
}
