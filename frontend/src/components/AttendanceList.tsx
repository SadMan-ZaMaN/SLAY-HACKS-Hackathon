import { MagnifyingGlass } from "@phosphor-icons/react";
import { useState } from "react";
import type { Worker } from "../api/types";

interface Props {
  workers: Worker[];
  usualJob: (workerId: string) => string;
  absent: ReadonlySet<string>;
  onToggle: (workerId: string) => void;
  onEveryoneIn: () => void;
}

/** Who came in today, as a ruled list of names. Tap a name to mark them absent; the plan updates by itself. */
export function AttendanceList({ workers, usualJob, absent, onToggle, onEveryoneIn }: Props) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = q
    ? workers.filter((w) => w.name.toLowerCase().includes(q) || usualJob(w.id).toLowerCase().includes(q))
    : workers;

  return (
    <section aria-labelledby="attendance-title">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="attendance-title" className="font-serif text-[32px] leading-tight tracking-[-0.01em]">
          Who's in
        </h2>
        <p className="text-sm text-muted">
          <span className="tabular-nums">{workers.length - absent.size}</span> in, <span className="tabular-nums">{absent.size}</span> absent
        </p>
      </div>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm">
        <p className="text-muted">Tap a name to mark someone absent. The plan updates by itself.</p>
        {absent.size > 0 && (
          <button type="button" onClick={onEveryoneIn} className="cursor-pointer underline decoration-hairline underline-offset-4 hover:decoration-ink">
            Mark everyone in
          </button>
        )}
      </div>

      <label className="mt-5 flex items-center gap-2.5 border-b border-muted transition-colors focus-within:border-ink">
        <MagnifyingGlass size={16} className="shrink-0 text-muted" aria-hidden="true" />
        <span className="sr-only">Find a person or job</span>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Find a person or job"
          className="h-11 w-full bg-transparent text-[15px] outline-none placeholder:text-muted"
        />
      </label>

      <ul className="mt-1 grid grid-cols-1 gap-x-6 sm:grid-cols-2 xl:grid-cols-3">
        {shown.map((w) => {
          const isAbsent = absent.has(w.id);
          return (
            <li key={w.id} className="border-b border-hairline">
              <button
                type="button"
                aria-pressed={isAbsent}
                onClick={() => onToggle(w.id)}
                className="group grid w-full cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-2 px-1.5 py-2.5 text-left transition-colors hover:bg-wash"
              >
                <span className={`truncate text-[15px] font-medium ${isAbsent ? "text-muted line-through decoration-muted" : ""}`}>{w.name}</span>
                {isAbsent ? (
                  <span className="text-[13px] font-medium text-alert-ink">Absent</span>
                ) : (
                  <span className="text-[13px] text-muted opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                    Mark absent
                  </span>
                )}
                <span className="col-span-2 truncate text-[13px] text-muted">{usualJob(w.id)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {shown.length === 0 && <p className="mt-4 text-sm text-muted">Nobody matches "{query}".</p>}
    </section>
  );
}
