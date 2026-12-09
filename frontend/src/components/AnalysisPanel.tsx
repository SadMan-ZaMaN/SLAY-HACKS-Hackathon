import { useState } from "react";
import { ApiError } from "../api/client";
import type { DayAnalysis, Suggestion } from "../api/types";
import { perHour } from "../lib/format";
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

/** How the latest counted hour went, and the one change that would help most. */
export function AnalysisPanel({ analysis, labels, opName, workerName, onAccept }: Props) {
  const latest = analysis.hours.at(-1);
  if (!latest) return null;

  const slowest = latest.steps.find((s) => s.operation_id === latest.bottleneck_operation_id);
  const onTarget = latest.finished !== null && latest.finished >= latest.target * 0.98;
  const short = latest.finished !== null ? Math.round(latest.target) - latest.finished : null;

  const sentences: string[] = [];
  if (latest.finished === null) sentences.push(`Step ${latest.steps.length} has no number, so finished shirts aren't known.`);
  if (onTarget) sentences.push("The line made its target. No change needed.");
  else if (slowest?.made != null) {
    sentences.push(`${slowest.name} was the slowest step: it made ${slowest.made}, and the steps after it waited for work.`);
    if (slowest.operation_id !== latest.planned_bottleneck_operation_id) {
      sentences.push(`The plan expected ${opName(latest.planned_bottleneck_operation_id)} to be the slowest.`);
    }
  }

  return (
    <section aria-labelledby="analysis-title">
      <p id="analysis-title" className="label-mono text-muted">
        How {latest.label} went
      </p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="font-mono text-[clamp(3.5rem,8vw,5.5rem)] leading-[0.9] font-medium tracking-[-0.06em]">{latest.finished ?? "–"}</span>
        <span className="text-[clamp(1.25rem,2.2vw,1.625rem)] leading-none font-medium font-stretch-[90%]">shirts finished</span>
        <span className="text-lg text-muted">
          of {perHour(latest.target)}
          {short !== null && short > 0 && <span className="text-alert-ink"> · {short} short</span>}
        </span>
      </p>
      <p className="mt-5 max-w-[56ch] text-lg text-muted">{sentences.join(" ")}</p>

      <div className="mt-8 max-w-xl">
        {analysis.suggestion ? (
          <SuggestionBox suggestion={analysis.suggestion} label={labels[analysis.suggestion.from_hour] ?? ""} seenIn={latest.label} opName={opName} onAccept={onAccept} />
        ) : (
          // On target, the summary above already says so.
          analysis.no_suggestion && !onTarget && <p className="border-t border-hairline pt-4 text-[15px] text-muted">{analysis.no_suggestion}</p>
        )}
      </div>

      <div className="mt-12">
        <HourProfile hour={latest} workerName={workerName} />
      </div>

      {analysis.hours.length > 1 && (
        <p className="mt-8 text-[15px] text-muted">
          Today so far: <span className="font-mono text-ink">{analysis.finished_today}</span> shirts finished, of{" "}
          <span className="font-mono">{perHour(analysis.target_so_far)}</span> planned.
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
        Suggestion put aside.{" "}
        <button type="button" onClick={() => setState("open")} className="cursor-pointer underline underline-offset-4 hover:text-ink">
          Show it again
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
      setProblem(error instanceof ApiError ? error.message : "Couldn't save the change. Try again.");
      setState("open");
    }
  }

  return (
    <div className="border-t border-ink pt-4">
      <p className="label-mono text-muted">One change for {label}</p>
      <p className="mt-3 text-[20px] leading-snug font-semibold font-stretch-[90%]">{move.workerName}</p>
      <ul className="mt-1 space-y-0.5">
        {move.jobs.map((job) => (
          <li key={job.operationId} className={`flex items-baseline justify-between gap-4 text-[15px] ${job.isNew ? "" : "text-muted"}`}>
            <span className="min-w-0">
              {opName(job.operationId)}
              {!job.isNew && <span className="ml-1.5 text-[13px]">stays</span>}
            </span>
            <span className="font-mono text-sm">{Math.round(job.share * 100)}%</span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[13px] text-muted">Now: {was || "no job"}</p>
      <p className="mt-4 text-[15px]">
        About <span className="font-mono font-medium">{perHour(suggestion.expected_after)}</span> an hour instead of{" "}
        <span className="font-mono">{perHour(suggestion.expected_now)}</span>{" "}
        <span className="text-muted">(+{perHour(gain)}), at the speeds seen in {seenIn}. Nobody else moves.</span>
      </p>
      <div className="mt-5 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={accept}
          disabled={state === "saving"}
          className="cursor-pointer bg-ink px-5 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-50"
        >
          {state === "saving" ? "Saving…" : `Make this change from ${label}`}
        </button>
        <button
          type="button"
          onClick={() => setState("dismissed")}
          disabled={state === "saving"}
          className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50"
        >
          Not now
        </button>
      </div>
      {problem && <p className="mt-2 text-[13px] text-alert-ink">{problem}</p>}
    </div>
  );
}
