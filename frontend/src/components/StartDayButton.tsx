import { Check } from "@phosphor-icons/react";
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { DayRecord, LinePlan } from "../api/types";
import { clockTime } from "../lib/format";

interface Props {
  /** Today as YYYY-MM-DD. */
  day: string;
  /** Today as saved, or null if it hasn't been started. */
  today: DayRecord | null;
  /** The plan on screen. */
  plan: LinePlan;
  /** True when the plan on screen is the one saved for today. */
  matches: boolean;
  absent: string[];
  /** People the supervisor kept in place: saved with the day, so no later plan moves them. */
  kept: string[];
  maxMoves: number | null;
  /** True while a new plan is being worked out: wait for it rather than save the old one. */
  busy: boolean;
  /** Why saving makes no sense right now, if it doesn't. The print button explains it, so this one stays quiet. */
  unavailable: string | null;
  onStarted: (record: DayRecord) => void;
}

type Status = { kind: "idle" } | { kind: "saving" } | { kind: "failed"; message: string };

/** Saves the plan on screen as today's plan, so every hour can be checked against it. */
export function StartDayButton({ day, today, plan, matches, absent, kept, maxMoves, busy, unavailable, onStarted }: Props) {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const current = today?.plans.at(-1) ?? null;

  async function start() {
    setStatus({ kind: "saving" });
    try {
      onStarted(await api.startDay(day, { absent, kept, max_moves: maxMoves, plan }));
      setStatus({ kind: "idle" });
    } catch (error) {
      setStatus({ kind: "failed", message: error instanceof ApiError ? error.message : "Couldn't save the plan. Try again." });
    }
  }

  if (current && matches) {
    return (
      <div>
        {/* Same size as the button it replaces, so nothing below jumps */}
        <p className="flex items-center gap-2.5 border border-ink px-4 py-3 text-[15px]">
          <Check weight="bold" className="size-4 shrink-0" aria-hidden="true" />
          <span className="font-medium">Today's plan</span>
          <span className="ml-auto font-mono text-[13px] text-muted">saved {clockTime(current.created_at)}</span>
        </p>
        <p className="mt-2 text-[13px] text-muted">Each hour's count will be checked against this plan.</p>
      </div>
    );
  }

  if (today && today.hours.length > 0) {
    return (
      <p className="text-[13px] text-muted">
        Hours are already counted against the plan saved at {current ? clockTime(current.created_at) : "the start"}, so this one can't replace it.
      </p>
    );
  }

  let note = today
    ? `Today was started at ${current ? clockTime(current.created_at) : "the start"} with a different plan. This replaces it.`
    : "Saves this plan as today's, so every hour can be checked against it.";
  if (unavailable) note = "";

  return (
    <div>
      <button
        type="button"
        onClick={start}
        disabled={busy || unavailable !== null || status.kind === "saving"}
        className="w-full cursor-pointer bg-ink px-4 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-50"
      >
        {status.kind === "saving" ? "Saving…" : today ? "Update today's plan" : "Start the day with this plan"}
      </button>
      <p className="mt-2 text-[13px] text-muted" aria-live="polite">
        {status.kind === "failed" ? <span className="text-alert-ink">{status.message}</span> : note}
      </p>
    </div>
  );
}
