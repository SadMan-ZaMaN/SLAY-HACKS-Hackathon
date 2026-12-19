import { useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import type { DayAnalysis, Suggestion } from "../api/types";
import { perHour } from "../lib/format";
import { useLang, useText } from "../lib/i18n";
import { toInstruction } from "../lib/moves";
import { HourProfile } from "./HourProfile";

interface Props {
  analysis: DayAnalysis;
  labels: string[];
  opName: (id: number) => string;
  workerName: (id: string) => string;
  /** Saves the suggested plan from its hour on. */
  onAccept: (suggestion: Suggestion) => Promise<void>;
}

const EN = {
  noFinished: (lastStep: number) => `Step ${lastStep} has no number, so finished shirts aren't known.`,
  onTarget: "The line made its target. No change needed.",
  slowest: (name: string, made: number) => `${name} was the slowest step: it made ${made}, and the steps after it waited for work.`,
  expected: (name: string) => `The plan expected ${name} to be the slowest.`,
  howWent: (label: string) => `How ${label} went`,
  shirtsFinished: "shirts finished",
  of: (target: string) => `of ${target}`,
  short: (n: number) => ` · ${n} short`,
  soFar: (finished: ReactNode, planned: ReactNode) => (
    <>
      Today so far: {finished} shirts finished, of {planned} planned.
    </>
  ),
  putAside: "Suggestion put aside.",
  showAgain: "Show it again",
  cantSave: "Couldn't save the change. Try again.",
  oneChange: (label: string) => `One change for ${label}`,
  stays: "stays",
  now: (was: string) => `Now: ${was || "no job"}`,
  expect: (after: ReactNode, now: ReactNode, gain: string, seenIn: string) => (
    <>
      About {after} an hour instead of {now} <span className="text-muted">(+{gain}), at the speeds seen in {seenIn}. Nobody else moves.</span>
    </>
  ),
  saving: "Saving…",
  makeChange: (label: string) => `Make this change from ${label}`,
  notNow: "Not now",
};

const BN: typeof EN = {
  noFinished: (lastStep: number) => `ধাপ ${lastStep}-এর কোনো সংখ্যা নেই, তাই কতগুলো শার্ট শেষ হয়েছে জানা নেই।`,
  onTarget: "লাইন লক্ষ্য পূরণ করেছে। কিছু বদলানোর দরকার নেই।",
  slowest: (name: string, made: number) => `${name} ছিল সবচেয়ে ধীর ধাপ: এটি ${made}টি বানিয়েছে, আর পরের ধাপগুলো কাজের জন্য অপেক্ষা করেছে।`,
  expected: (name: string) => `প্ল্যান অনুযায়ী ${name} সবচেয়ে ধীর হওয়ার কথা ছিল।`,
  howWent: (label: string) => `${label} কেমন গেল`,
  shirtsFinished: "শার্ট শেষ হয়েছে",
  of: (target: string) => `লক্ষ্য ছিল ${target}`,
  short: (n: number) => ` · ${n}টি কম`,
  soFar: (finished: ReactNode, planned: ReactNode) => (
    <>
      আজ এ পর্যন্ত: {finished}টি শার্ট শেষ হয়েছে, প্ল্যান ছিল {planned}টি।
    </>
  ),
  putAside: "পরামর্শটি সরিয়ে রাখা হয়েছে।",
  showAgain: "আবার দেখান",
  cantSave: "বদলটি সেভ করা গেল না। আবার চেষ্টা করুন।",
  oneChange: (label: string) => `${label}-এর জন্য একটি বদল`,
  stays: "থাকছে",
  now: (was: string) => `এখন: ${was || "কোনো কাজ নেই"}`,
  expect: (after: ReactNode, now: ReactNode, gain: string, seenIn: string) => (
    <>
      ঘণ্টায় প্রায় {after}টি, এখনকার {now}টির বদলে{" "}
      <span className="text-muted">(+{gain}), {seenIn}-এ দেখা গতিতে। আর কেউ সরবেন না।</span>
    </>
  ),
  saving: "সেভ হচ্ছে…",
  makeChange: (label: string) => `${label} থেকে এই বদল করুন`,
  notNow: "এখন না",
};

const TEXT = { en: EN, bn: BN };

type NoSuggestion = NonNullable<DayAnalysis["no_suggestion_reason"]>;

/**
 * Why there's no suggestion, in Bangla. In English the server's own words are shown;
 * a Record over every reason code makes a new code without Bangla words a type error.
 */
const NO_SUGGESTION_BN: Record<NoSuggestion, (label: string, first: string) => string> = {
  last_hour: () => "এটিই ছিল দিনের শেষ ঘণ্টা।",
  already_changed: () => "পরের ঘণ্টার প্ল্যান আপনি আগেই বদলেছেন। সেই ঘণ্টার সংখ্যাই দেখাবে বদলটা কেমন কাজ করল।",
  unusual: (label) => `${label} অস্বাভাবিক হিসেবে চিহ্নিত, তাই এটি থেকে কোনো বদলের পরামর্শ নেই। পরের স্বাভাবিক ঘণ্টা দেখাবে লাইন কোথায় দাঁড়িয়ে।`,
  no_numbers: () => "এই ঘণ্টার কোনো সংখ্যা নেই, তাই কিছু বলা যাচ্ছে না।",
  on_target: () => "লাইন লক্ষ্য পূরণ করেছে। কিছু বদলানোর দরকার নেই।",
  near_target: () => "লাইন লক্ষ্যের কাছাকাছি পৌঁছেছে। কিছু বদলানোর দরকার নেই।",
  no_change_possible: () => "উপস্থিত লোকজন দিয়ে একটি বদলও করা সম্ভব নয়।",
  balanced: () => "একটি বদলে তেমন লাভ হবে না। একটি বদলে যতটা সম্ভব, লাইন ততটাই সমান।",
  nothing_counted: (_label, first) => `এখনো কিছু গোনা হয়নি। আগে ${first} সেভ করুন।`,
};

/** How the latest counted hour went, and the one change that would help most. */
export function AnalysisPanel({ analysis, labels, opName, workerName, onAccept }: Props) {
  const lang = useLang();
  const t = TEXT[lang];
  const latest = analysis.hours.at(-1);
  if (!latest) return null;

  const slowest = latest.steps.find((s) => s.operation_id === latest.bottleneck_operation_id);
  const onTarget = latest.finished !== null && latest.finished >= latest.target * 0.98;
  const short = latest.finished !== null ? Math.round(latest.target) - latest.finished : null;

  const sentences: string[] = [];
  if (latest.finished === null) sentences.push(t.noFinished(latest.steps.length));
  if (onTarget) sentences.push(t.onTarget);
  else if (slowest?.made != null) {
    sentences.push(t.slowest(slowest.name, slowest.made));
    if (slowest.operation_id !== latest.planned_bottleneck_operation_id) {
      sentences.push(t.expected(opName(latest.planned_bottleneck_operation_id)));
    }
  }
  const reason = analysis.no_suggestion_reason;
  const noSuggestion = lang === "bn" && reason ? NO_SUGGESTION_BN[reason](latest.label, labels[0] ?? "") : analysis.no_suggestion;

  return (
    <section aria-labelledby="analysis-title">
      <h2 id="analysis-title" className="label-mono text-muted">
        {t.howWent(latest.label)}
      </h2>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="font-mono text-[clamp(3.5rem,8vw,5.5rem)] leading-[0.9] font-medium tracking-[-0.06em]">{latest.finished ?? "–"}</span>
        <span className="text-[clamp(1.25rem,2.2vw,1.625rem)] leading-none font-medium font-stretch-[90%]">{t.shirtsFinished}</span>
        <span className="text-lg text-muted">
          {t.of(perHour(latest.target))}
          {short !== null && short > 0 && <span className="text-alert-ink">{t.short(short)}</span>}
        </span>
      </p>
      <p className="mt-5 max-w-[56ch] text-lg text-muted">{sentences.join(" ")}</p>

      <div className="mt-8 max-w-xl">
        {analysis.suggestion ? (
          <SuggestionBox suggestion={analysis.suggestion} label={labels[analysis.suggestion.from_hour] ?? ""} seenIn={latest.label} opName={opName} onAccept={onAccept} />
        ) : (
          // On target, the summary above already says so.
          noSuggestion && !onTarget && <p className="border-t border-hairline pt-4 text-[15px] text-muted">{noSuggestion}</p>
        )}
      </div>

      <div className="mt-12">
        <HourProfile hour={latest} workerName={workerName} />
      </div>

      {analysis.hours.length > 1 && (
        <p className="mt-8 text-[15px] text-muted">
          {t.soFar(
            <span className="font-mono text-ink">{analysis.finished_today}</span>,
            <span className="font-mono">{perHour(analysis.target_so_far)}</span>,
          )}
        </p>
      )}
    </section>
  );
}

function SuggestionBox({
  suggestion,
  label,
  seenIn,
  opName,
  onAccept,
}: {
  suggestion: Suggestion;
  label: string;
  seenIn: string;
  opName: (id: number) => string;
  onAccept: (suggestion: Suggestion) => Promise<void>;
}) {
  const t = useText(TEXT);
  const [state, setState] = useState<"open" | "saving" | "dismissed">("open");
  const [problem, setProblem] = useState<string | null>(null);
  const move = toInstruction(suggestion.move);
  const gain = suggestion.expected_after - suggestion.expected_now;
  const was = Object.entries(suggestion.move.before)
    .map(([id, share]) => `${opName(Number(id))} ${Math.round(share * 100)}%`)
    .join(", ");

  if (state === "dismissed") {
    return (
      <p className="border-t border-hairline pt-4 text-[15px] text-muted">
        {t.putAside}{" "}
        <button type="button" onClick={() => setState("open")} className="cursor-pointer underline underline-offset-4 hover:text-ink">
          {t.showAgain}
        </button>
      </p>
    );
  }

  async function accept() {
    setState("saving");
    setProblem(null);
    try {
      await onAccept(suggestion);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : t.cantSave);
      setState("open");
    }
  }

  return (
    <div className="border-t border-ink pt-4">
      <p className="label-mono text-muted">{t.oneChange(label)}</p>
      <p className="mt-3 text-[20px] leading-snug font-semibold font-stretch-[90%]">{move.workerName}</p>
      <ul className="mt-1 space-y-0.5">
        {move.jobs.map((job) => (
          <li key={job.operationId} className={`flex items-baseline justify-between gap-4 text-[15px] ${job.isNew ? "" : "text-muted"}`}>
            <span className="min-w-0">
              {opName(job.operationId)}
              {!job.isNew && <span className="ml-1.5 text-[13px]">{t.stays}</span>}
            </span>
            <span className="font-mono text-sm">{Math.round(job.share * 100)}%</span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[13px] text-muted">{t.now(was)}</p>
      <p className="mt-4 text-[15px]">
        {t.expect(
          <span className="font-mono font-medium">{perHour(suggestion.expected_after)}</span>,
          <span className="font-mono">{perHour(suggestion.expected_now)}</span>,
          perHour(gain),
          seenIn,
        )}
      </p>
      <div className="mt-5 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={accept}
          disabled={state === "saving"}
          className="cursor-pointer bg-ink px-5 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-50"
        >
          {state === "saving" ? t.saving : t.makeChange(label)}
        </button>
        <button
          type="button"
          onClick={() => setState("dismissed")}
          disabled={state === "saving"}
          className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50"
        >
          {t.notNow}
        </button>
      </div>
      {problem && <p className="mt-2 text-[13px] text-alert-ink">{problem}</p>}
    </div>
  );
}
