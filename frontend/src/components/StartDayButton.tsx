import { ArrowRight, Check } from "@phosphor-icons/react";
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { DayRecord, LinePlan } from "../api/types";
import { clockTime } from "../lib/format";
import { useLang, useText } from "../lib/i18n";
import { Link } from "./Link";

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

const EN = {
  failed: "Couldn't save the plan. Try again.",
  todaysPlan: "Today's plan",
  saved: (time: string) => `saved ${time}`,
  checkedAgainst: "Each hour's count will be checked against this plan.",
  alreadyCounted: (time: string | null) =>
    `Hours are already counted against the plan saved at ${time ?? "the start"}, so this one can't replace it.`,
  replaces: (time: string | null) => `Today was started at ${time ?? "the start"} with a different plan. This replaces it.`,
  saves: "Saves this plan as today's, so every hour can be checked against it.",
  saving: "Saving…",
  update: "Update today's plan",
  start: "Start the day with this plan",
  toHour: "Go to This hour",
};

const BN: typeof EN = {
  failed: "প্ল্যান সেভ করা গেল না। আবার চেষ্টা করুন।",
  todaysPlan: "আজকের প্ল্যান",
  saved: (time: string) => `${time}-এ সেভ`,
  checkedAgainst: "প্রতি ঘণ্টার গোনা এই প্ল্যানের সাথে মেলানো হবে।",
  alreadyCounted: (time: string | null) =>
    `${time ? `${time}-এ` : "শুরুতে"} সেভ করা প্ল্যান ধরে ঘণ্টা গোনা শুরু হয়ে গেছে, তাই এই প্ল্যান সেটির জায়গা নিতে পারবে না।`,
  replaces: (time: string | null) => `আজকের দিন ${time ? `${time}-এ ` : ""}অন্য একটি প্ল্যান দিয়ে শুরু হয়েছিল। এই প্ল্যান সেটির জায়গা নেবে।`,
  saves: "এই প্ল্যানকে আজকের প্ল্যান হিসেবে সেভ করে, যাতে প্রতি ঘণ্টা এর সাথে মেলানো যায়।",
  saving: "সেভ হচ্ছে…",
  update: "আজকের প্ল্যান বদলান",
  start: "এই প্ল্যান দিয়ে দিন শুরু করুন",
  toHour: "এই ঘণ্টায় যান",
};

const TEXT = { en: EN, bn: BN };

type Status = { kind: "idle" } | { kind: "saving" } | { kind: "failed"; message: string };

/** Once the day is under way, the next thing to do is count the hour. */
function ToHour({ label }: { label: string }) {
  return (
    <Link
      href="/hour"
      className="hit mt-1 inline-flex min-h-9 items-center gap-1.5 text-[13px] underline decoration-hairline underline-offset-4 hover:decoration-current"
    >
      {label}
      <ArrowRight className="size-3.5" aria-hidden="true" />
    </Link>
  );
}

/** Saves the plan on screen as today's plan, so every hour can be checked against it. */
export function StartDayButton({ day, today, plan, matches, absent, kept, maxMoves, busy, unavailable, onStarted }: Props) {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const lang = useLang();
  const t = useText(TEXT);
  const current = today?.plans.at(-1) ?? null;
  const savedAt = current ? clockTime(current.created_at, lang) : null;

  async function start() {
    setStatus({ kind: "saving" });
    try {
      onStarted(await api.startDay(day, { absent, kept, max_moves: maxMoves, plan }));
      setStatus({ kind: "idle" });
    } catch (error) {
      setStatus({ kind: "failed", message: error instanceof ApiError ? error.message : t.failed });
    }
  }

  if (current && matches) {
    return (
      <div>
        {/* Same size as the button it replaces, so nothing below jumps */}
        <p className="flex items-center gap-2.5 border border-ink px-4 py-3 text-[15px]">
          <Check weight="bold" className="size-4 shrink-0" aria-hidden="true" />
          <span className="font-medium whitespace-nowrap">{t.todaysPlan}</span>
          {/* Plex Mono has no Bangla letters: a Bangla time stays in the text face rather than mixing two fonts in one word */}
          <span className={`ml-auto text-[13px] whitespace-nowrap text-muted ${lang === "bn" ? "" : "font-mono"}`}>{t.saved(savedAt ?? "")}</span>
        </p>
        <p className="mt-2 text-[13px] text-muted">{t.checkedAgainst}</p>
        <ToHour label={t.toHour} />
      </div>
    );
  }

  if (today && today.hours.length > 0) {
    return (
      <div>
        <p className="text-[13px] text-muted">{t.alreadyCounted(savedAt)}</p>
        <ToHour label={t.toHour} />
      </div>
    );
  }

  let note = today ? t.replaces(savedAt) : t.saves;
  if (unavailable) note = "";

  return (
    <div>
      <button
        type="button"
        onClick={start}
        disabled={busy || unavailable !== null || status.kind === "saving"}
        className="w-full cursor-pointer bg-ink px-4 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-50"
      >
        {status.kind === "saving" ? t.saving : today ? t.update : t.start}
      </button>
      <p className="mt-2 text-[13px] text-muted" aria-live="polite">
        {status.kind === "failed" ? <span className="text-alert-ink">{status.message}</span> : note}
      </p>
    </div>
  );
}
