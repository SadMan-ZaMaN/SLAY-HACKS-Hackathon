import type { CSSProperties } from "react";
import type { Move, Style } from "../api/types";
import { percent, plural } from "../lib/format";
import { instructionsInWalkingOrder } from "../lib/moves";

interface Props {
  moves: Move[];
  style: Style;
  /** Moves the unlimited plan needs. The slider runs from 0 to this. */
  unlimitedMoves: number | null;
  maxMoves: number | null;
  onMaxMovesChange: (value: number | null) => void;
  loading: boolean;
}

/**
 * What the supervisor tells each person, numbered in walking order so the
 * supervisor can walk the line once, from the first step to the last.
 */
export function MovesPanel({ moves, style, unlimitedMoves, maxMoves, onMaxMovesChange, loading }: Props) {
  const opName = (id: number) => style.operations.find((op) => op.id === id)?.name ?? `Step ${id}`;
  const instructions = instructionsInWalkingOrder(moves);

  return (
    <section aria-labelledby="moves-title" aria-busy={loading}>
      <div className="flex items-baseline justify-between gap-4">
        <h2 id="moves-title" className="font-serif text-[32px] leading-tight tracking-[-0.01em]">
          Moves for today
        </h2>
        <span className="text-sm text-muted">{loading ? <span className="italic">Recalculating…</span> : plural(moves.length, "move")}</span>
      </div>
      <p className="mt-1 text-sm text-muted">In walking order. Percentages are shares of each person's hour.</p>

      {unlimitedMoves !== null && unlimitedMoves > 0 && (
        <MovesSlider max={unlimitedMoves} value={maxMoves} onChange={onMaxMovesChange} />
      )}

      {instructions.length === 0 ? (
        <p className="mt-6 font-serif text-[22px] text-muted italic">Everyone stays in their usual seat.</p>
      ) : (
        <ol className={`transition-opacity duration-200 ${loading ? "opacity-50" : ""}`}>
          {instructions.map((m, i) => (
            <li key={m.workerId} className="grid grid-cols-[2.25rem_minmax(0,1fr)] items-baseline border-b border-hairline py-4">
              <span className="font-serif text-[24px] leading-none tabular-nums text-muted" aria-hidden="true">
                {i + 1}
              </span>
              <div className="min-w-0">
                <p className="flex flex-wrap items-baseline gap-x-2.5">
                  <span className="font-semibold">{m.workerName}</span>
                  <span className="text-[13px] text-muted">
                    {m.usualJobs.length > 0 ? `usually ${m.usualJobs.map(opName).join(" and ")}` : "spare today"}
                  </span>
                </p>
                <ul className="mt-1.5 space-y-0.5">
                  {m.jobs.map((job) => (
                    <li key={job.operationId} className={`flex items-baseline justify-between gap-4 text-[15px] ${job.isNew ? "" : "text-muted"}`}>
                      <span className="min-w-0">
                        {opName(job.operationId)}
                        {!job.isNew && <span className="ml-1.5 text-[13px]">usual</span>}
                      </span>
                      <span className="tabular-nums">{percent(job.share)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function MovesSlider({ max, value, onChange }: { max: number; value: number | null; onChange: (v: number | null) => void }) {
  const position = value ?? max;
  const fill = `${(position / max) * 100}%`;
  return (
    <div className="mt-5 border-y border-hairline pt-4 pb-3">
      <div className="flex items-baseline justify-between gap-4 text-sm">
        <label htmlFor="max-moves">Moves you're willing to make</label>
        <span className="tabular-nums text-muted">{value === null ? "No limit" : `Up to ${value}`}</span>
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
