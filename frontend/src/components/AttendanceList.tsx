import { MagnifyingGlass } from "@phosphor-icons/react";
import { useState } from "react";
import type { Worker } from "../api/types";
import { useText } from "../lib/i18n";

interface Props {
  workers: Worker[];
  usualJob: (workerId: string) => string;
  absent: ReadonlySet<string>;
  onToggle: (workerId: string) => void;
  onEveryoneIn: () => void;
}

const EN = {
  title: "Who's in",
  present: " in, ",
  absentCount: " absent",
  hint: "Tap a name to mark someone absent. The plan updates by itself.",
  everyoneIn: "Mark everyone in",
  find: "Find a person or job",
  absent: "Absent",
  markAbsent: "Mark absent",
  noMatch: (query: string) => `Nobody matches "${query}".`,
};

const BN: typeof EN = {
  title: "কে কে এসেছেন",
  present: " জন উপস্থিত, ",
  absentCount: " জন অনুপস্থিত",
  hint: "কাউকে অনুপস্থিত দেখাতে তাঁর নামে চাপুন। প্ল্যান নিজেই বদলে যাবে।",
  everyoneIn: "সবাইকে উপস্থিত দেখান",
  find: "কর্মী বা কাজ খুঁজুন",
  absent: "অনুপস্থিত",
  markAbsent: "অনুপস্থিত দেখান",
  noMatch: (query: string) => `"${query}" দিয়ে কাউকে পাওয়া গেল না।`,
};

const TEXT = { en: EN, bn: BN };

/** Who came in today, as a ruled list of names. Tap a name to mark them absent; the plan updates by itself. */
export function AttendanceList({ workers, usualJob, absent, onToggle, onEveryoneIn }: Props) {
  const t = useText(TEXT);
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = q
    ? workers.filter((w) => w.name.toLowerCase().includes(q) || usualJob(w.id).toLowerCase().includes(q))
    : workers;

  return (
    <section aria-labelledby="attendance-title">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="attendance-title" className="heading">
          {t.title}
        </h2>
        <p className="text-sm text-muted">
          <span className="tabular-nums">{workers.length - absent.size}</span>
          {t.present}
          <span className="tabular-nums">{absent.size}</span>
          {t.absentCount}
        </p>
      </div>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm">
        <p className="text-muted">{t.hint}</p>
        {absent.size > 0 && (
          <button type="button" onClick={onEveryoneIn} className="hit cursor-pointer underline decoration-hairline underline-offset-4 hover:decoration-ink">
            {t.everyoneIn}
          </button>
        )}
      </div>

      <label className="mt-5 flex items-center gap-2.5 border-b border-muted transition-colors focus-within:border-ink">
        <MagnifyingGlass size={16} className="shrink-0 text-muted" aria-hidden="true" />
        <span className="sr-only">{t.find}</span>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t.find}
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
                  <span className="text-[13px] font-medium text-alert-ink">{t.absent}</span>
                ) : (
                  <span className="text-[13px] text-muted opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                    {t.markAbsent}
                  </span>
                )}
                <span className="col-span-2 truncate text-[13px] text-muted">{usualJob(w.id)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {shown.length === 0 && <p className="mt-4 text-sm text-muted">{t.noMatch(query)}</p>}
    </section>
  );
}
