import { Check } from "@phosphor-icons/react";

interface Props {
  labels: string[];
  saved: ReadonlySet<number>;
  /** Saved hours marked unusual: shown, but not learned from. */
  unusual: ReadonlySet<number>;
  /** The first hour not saved yet, or -1 when all are. */
  next: number;
  /** Shirts finished in each saved hour, once the analysis has them. */
  finished: ReadonlyMap<number, number | null>;
  onPick: (hour: number) => void;
}

/** The day's hours, like the columns of the sheet: saved ones ticked, each one tappable. */
export function HourStrip({ labels, saved, unusual, next, finished, onPick }: Props) {
  return (
    <section aria-labelledby="hours-title">
      <h2 id="hours-title" className="heading">
        Today's hours
      </h2>
      <p className="mt-1 text-sm text-muted">Shirts finished in each saved hour. Tap an hour to type its numbers, or to fix one.</p>
      <ol className="mt-5 grid grid-cols-4 gap-px border border-hairline bg-hairline sm:grid-cols-8">
        {labels.map((label, hour) => {
          const isSaved = saved.has(hour);
          return (
            <li key={label}>
              <button
                type="button"
                onClick={() => onPick(hour)}
                aria-label={`${label}, ${isSaved ? (unusual.has(hour) ? "saved, unusual" : "saved") : hour === next ? "next" : "not yet"}`}
                className={`flex h-full w-full cursor-pointer flex-col items-start bg-ground px-3 py-3 text-left hover:bg-wash ${
                  hour === next ? "shadow-[inset_0_-2px_0_var(--color-ink)]" : ""
                }`}
              >
                <span className={`font-mono text-[15px] font-medium ${isSaved || hour === next ? "" : "text-muted"}`}>{label}</span>
                <span className="mt-1 flex items-center gap-1 text-[13px] text-muted">
                  {isSaved ? (
                    <>
                      <Check weight="bold" className="size-3.5 text-ink" aria-hidden="true" />
                      {finished.get(hour) != null ? <span className="font-mono text-ink">{finished.get(hour)}</span> : "Saved"}
                    </>
                  ) : hour === next ? (
                    "Next"
                  ) : (
                    " "
                  )}
                </span>
                {isSaved && unusual.has(hour) && <span className="mt-1 font-mono text-[11px] tracking-[0.04em] text-muted uppercase">Unusual</span>}
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
