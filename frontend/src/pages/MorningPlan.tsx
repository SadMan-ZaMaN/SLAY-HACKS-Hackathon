import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api } from "../api/client";
import type { DayRecord, LearningSummary, PlanResponse } from "../api/types";
import { AttendanceList } from "../components/AttendanceList";
import { LineProfile } from "../components/LineProfile";
import { MovesPanel } from "../components/MovesPanel";
import { Notice } from "../components/Notice";
import { OutputComparison, metricsFor, type PlanView } from "../components/OutputComparison";
import { PrintSheetButton } from "../components/PrintSheetButton";
import { RetryButton } from "../components/RetryButton";
import { StartDayButton } from "../components/StartDayButton";
import { useLineData, type LineData } from "../hooks/useLineData";
import { usePlan } from "../hooks/usePlan";
import { useTweenedNumber } from "../hooks/useTweenedNumber";
import { joinNames, percent, perHour, plural } from "../lib/format";
import { samePlan } from "../lib/plans";

/** Before today is started, the page opens mid-use: a realistic morning with three people absent. */
const SAMPLE_ABSENT = ["W08", "W17", "W32"];

const VIEW_TITLES: Record<PlanView, string> = {
  usual_full_line: "A normal day, step by step",
  usual_after_absence: "If nobody moves, step by step",
  quick_fix: "The quick fix, step by step",
  optimized: "This plan, step by step",
};

export function MorningPlan() {
  const { data, error: loadError, retry } = useLineData();

  if (loadError) {
    return (
      <Notice title="Can't load the line" action={<RetryButton onClick={retry} />}>
        {loadError}
      </Notice>
    );
  }
  if (!data) return <Skeleton />;
  return <MorningPlanReady data={data} />;
}

/** The page once the line and today's saved day are known, so its state can start from them. */
function MorningPlanReady({ data }: { data: LineData }) {
  const [today, setToday] = useState<DayRecord | null>(data.today);
  const [absent, setAbsent] = useState<ReadonlySet<string>>(() => new Set(data.today?.absent ?? SAMPLE_ABSENT));
  const [kept, setKept] = useState<readonly string[]>(() => data.today?.kept ?? []);
  const [maxMoves, setMaxMoves] = useState<number | null>(data.today?.max_moves ?? null);
  const [view, setView] = useState<PlanView>("optimized");
  const [unlimitedMoves, setUnlimitedMoves] = useState<number | null>(null);
  const absentList = useMemo(() => [...absent].sort(), [absent]);
  const keptList = useMemo(() => [...kept].sort(), [kept]);
  // Same people absent and kept, and the same move limit, as the day was started with: show the saved plan itself.
  const showSaved =
    today !== null &&
    maxMoves === today.max_moves &&
    absentList.join() === [...today.absent].sort().join() &&
    keptList.join() === [...(today.kept ?? [])].sort().join();
  const { result, error, loading } = usePlan(absentList, keptList, maxMoves, true, data.day, showSaved);
  const heroRef = useRef<HTMLDivElement>(null);
  const heroOnScreen = useOnScreen(heroRef);
  const movesRef = useRef<HTMLDivElement>(null);
  const movesHaveMore = useMoreBelow(movesRef);

  // The slider's range comes from the plan with no move limit.
  useEffect(() => {
    if (result && result.maxMoves === null) setUnlimitedMoves(result.response.optimized.moves.length);
  }, [result]);

  // A saved move limit comes back before any unlimited plan has been seen, so ask for one once.
  useEffect(() => {
    if (unlimitedMoves !== null || maxMoves === null) return;
    const controller = new AbortController();
    api
      .plan({ absent: absentList, keep: keptList, max_moves: null, day: data.day }, controller.signal)
      .then((r) => setUnlimitedMoves(r.optimized.moves.length))
      .catch(() => {}); // the slider just stays hidden
    return () => controller.abort();
  }, [absentList, keptList, maxMoves, unlimitedMoves, data.day]);

  const { style, overview } = data;
  const workers = overview.line.workers;
  const workerName = (id: string) => workers.find((w) => w.id === id)?.name ?? id;
  const opName = (id: number) => style.operations.find((op) => op.id === id)?.name ?? `Step ${id}`;
  const usualJob = (workerId: string) =>
    Object.keys(overview.line.standard_plan.allocations[workerId] ?? {})
      .map((id) => opName(Number(id)))
      .join(" and ");

  function toggle(workerId: string) {
    if (!absent.has(workerId)) setKept((previous) => previous.filter((id) => id !== workerId)); // absent people can't be kept in place
    setAbsent((previous) => {
      const next = new Set(previous);
      if (next.has(workerId)) next.delete(workerId);
      else next.add(workerId);
      return next;
    });
    setMaxMoves(null); // a new situation: start again from the best plan
  }

  /** The supervisor's override: this person stays in their usual seat, and the plan is made again around them. */
  function keepInPlace(workerId: string) {
    setKept((previous) => (previous.includes(workerId) ? previous : [...previous, workerId]));
    setMaxMoves(null);
  }

  function letMove(workerId: string) {
    setKept((previous) => previous.filter((id) => id !== workerId));
    setMaxMoves(null);
  }

  const response = result?.response;
  const savedPlan = today?.plans.at(-1)?.plan;
  // Compares the seats themselves, so the plan just saved counts as saved straight away.
  const matchesSaved = showSaved && response !== undefined && savedPlan !== undefined && samePlan(savedPlan, response.optimized.plan);
  const stopsLine =
    response?.optimized.metrics.output_per_hour !== 0 ? null
    : kept.length > 0 ? "Let someone kept in place move first: this plan stops the line."
    : "Allow more moves first: this plan stops the line.";
  const problem = error
    ? {
        title: error.status === 409 ? "The line can't run with these people" : "No plan right now",
        body: error.status === 409 ? `${error.message}. Mark someone in, or train a backup for that step.` : error.message,
      }
    : null;
  const fade = `transition-opacity duration-200 ${loading ? "opacity-60" : ""}`;

  return (
    <div>
      <h1 className="sr-only">Morning plan for Line A</h1>

      {problem ? (
        <div className="max-w-2xl">
          <Notice title={problem.title}>{problem.body}</Notice>
        </div>
      ) : !response ? (
        <ResultSkeleton />
      ) : (
        <>
          <section aria-label="Today's result" className={fade}>
            <div className="grid grid-cols-1 items-end gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_300px]">
              <div ref={heroRef}>
                <Hero response={response} absentCount={absent.size} keptNames={kept.map(workerName)} maxMoves={result?.maxMoves ?? null} loading={loading} />
              </div>
              <div>
                <FactBox response={response} absentNames={absentList.map(workerName)} keptNames={kept.map(workerName)} />
                <div className="mt-6 space-y-5">
                  <StartDayButton
                    day={data.day}
                    today={today}
                    plan={response.optimized.plan}
                    matches={matchesSaved}
                    absent={absentList}
                    kept={keptList}
                    maxMoves={maxMoves}
                    busy={loading}
                    unavailable={stopsLine}
                    onStarted={setToday}
                  />
                  <PrintSheetButton plan={response.optimized.plan} busy={loading} unavailable={stopsLine} primary={matchesSaved} />
                </div>
              </div>
            </div>
            <div className="mt-12 lg:mt-16">
              <OutputComparison response={response} absentCount={absent.size} view={view} onSelect={setView} />
            </div>
          </section>

          <section aria-label="The line" className={`mt-16 lg:mt-24 ${fade}`}>
            <LineProfile
              title={VIEW_TITLES[view]}
              metrics={metricsFor(response, view)}
              style={style}
              workerName={workerName}
              yMax={scaleTop(response)}
            />
          </section>
        </>
      )}

      <div className="mt-16 grid grid-cols-1 items-start gap-x-16 gap-y-16 lg:mt-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* On a laptop the moves stay in view beside the long attendance list */}
        <div
          ref={movesRef}
          className={`lg:sticky lg:top-8 lg:max-h-[calc(100dvh-4rem)] lg:overflow-y-auto lg:pr-2 lg:pb-6 lg:[scrollbar-width:thin] ${movesHaveMore ? "fade-bottom" : ""}`}
        >
          {problem ? (
            // Repeated here because on a laptop this column stays in view while the list scrolls.
            <div className="hidden lg:block">
              <Notice title={problem.title}>{problem.body}</Notice>
            </div>
          ) : (
            response && (
              <MovesPanel
                moves={response.optimized.moves}
                style={style}
                unlimitedMoves={unlimitedMoves}
                maxMoves={maxMoves}
                onMaxMovesChange={setMaxMoves}
                kept={[...kept]}
                workerName={workerName}
                usualJob={usualJob}
                onKeep={keepInPlace}
                onLetMove={letMove}
                loading={loading}
              />
            )
          )}
        </div>
        <AttendanceList
          workers={workers}
          usualJob={usualJob}
          absent={absent}
          onToggle={toggle}
          onEveryoneIn={() => {
            setAbsent(new Set());
            setMaxMoves(null);
          }}
        />
      </div>

      {/* Phone: keep the result (or the problem) in view while scrolling the attendance list */}
      {(problem || response) && (
        <div
          className={`fixed inset-x-0 bottom-0 z-10 border-t px-5 py-3 backdrop-blur transition-transform duration-200 lg:hidden ${
            problem ? "border-alert bg-alert-soft/95" : "border-hairline bg-ground/95"
          } ${heroOnScreen && !problem ? "translate-y-full" : ""}`}
          aria-hidden={heroOnScreen && !problem}
        >
          {problem ? (
            <p className="text-sm">
              <span className="font-medium text-alert-ink">The line can't run.</span> {error?.message}
            </p>
          ) : (
            response && (
              <div className="flex items-baseline justify-between gap-4">
                <p>
                  <span className="font-mono text-[30px] leading-none font-medium tracking-[-0.05em]">{perHour(response.optimized.metrics.output_per_hour)}</span>{" "}
                  <span className="font-medium">shirts an hour</span>
                </p>
                <p className="font-mono text-[13px] text-muted">{loading ? "Recalculating…" : plural(response.optimized.moves.length, "move")}</p>
              </div>
            )
          )}
        </div>
      )}
    </div>
  );
}

function Hero({
  response,
  absentCount,
  keptNames,
  maxMoves,
  loading,
}: {
  response: PlanResponse;
  absentCount: number;
  keptNames: string[];
  maxMoves: number | null;
  loading: boolean;
}) {
  const best = response.optimized.metrics;
  const shown = useTweenedNumber(best.output_per_hour);
  const moves = response.optimized.moves.length;
  const quickMoves = response.quick_fix.moves.length;
  const quick = response.quick_fix.metrics.output_per_hour;
  const usualAfter = response.usual_after_absence.output_per_hour;
  const normal = response.usual_full_line.output_per_hour;
  const gainOverQuick = best.output_per_hour - quick;

  let summary: string;
  if (best.output_per_hour === 0 && keptNames.length > 0) {
    const stopped = best.capacities.find((c) => c.operation_id === best.bottleneck_operation_id)?.name ?? "a step";
    const letMove = keptNames.length === 1 ? `Let ${keptNames[0]} move.` : "Let one of them move.";
    summary = `With ${keptWho(keptNames)} kept in place, nobody can cover ${stopped}. ${letMove}`;
  } else if (best.output_per_hour === 0) {
    summary = `With only ${plural(maxMoves ?? moves, "move")} the line can't restart. Allow more moves on the slider below.`;
  } else if (absentCount === 0) {
    summary = `Everyone is in. With ${plural(moves, "move")}, the line makes ${perHour(best.output_per_hour - normal)} more an hour than in its usual seats.`;
  } else {
    const who = `${absentCount === 1 ? "One person is" : `${numberWord(absentCount)} people are`} absent.`;
    const without = usualAfter === 0 ? "Without changes the line would stop." : `Without changes it would make ${perHour(usualAfter)} an hour.`;
    let versusQuick: string;
    if (gainOverQuick >= 0.5) {
      versusQuick = `This plan makes ${perHour(gainOverQuick)} more an hour than the quick fix, with ${plural(moves, "move")}.`;
    } else if (gainOverQuick > -0.5) {
      versusQuick = `This plan matches the quick fix, with ${plural(moves, "move")}.`;
    } else {
      versusQuick = `The quick fix makes ${perHour(-gainOverQuick)} more here because it uses ${plural(quickMoves, "move")}. Allow more moves to beat it.`;
    }
    summary = `${who} ${without} ${versusQuick}`;
  }
  if (best.output_per_hour > 0 && response.if_nobody_kept) summary += ` ${keepingCost(keptNames, best.output_per_hour, moves, response.if_nobody_kept)}`;

  return (
    <div>
      <p className="label-mono text-muted">
        Best plan for today
        {loading && <span> · Recalculating…</span>}
      </p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-2">
        <span className="font-mono text-[clamp(5.5rem,13vw,8.75rem)] leading-[0.85] font-medium tracking-[-0.07em]">{perHour(shown)}</span>
        <span className="text-[clamp(1.5rem,2.6vw,1.875rem)] leading-none font-medium font-stretch-[90%]">shirts an hour</span>
      </p>
      <p className="mt-7 max-w-[52ch] text-lg text-muted">{summary}</p>
    </div>
  );
}

/** What keeping people in place costs, in output and in moves: the supervisor decides, knowing both. */
function keepingCost(names: string[], output: number, moves: number, free: { output_per_hour: number; moves: number }): string {
  const who = `Keeping ${keptWho(names)} in place`;
  const lost = free.output_per_hour - output;
  const extraMoves = moves - free.moves;
  if (lost >= 0.5 && extraMoves > 0) return `${who} costs ${perHour(lost)} shirts an hour and ${plural(extraMoves, "more move")}.`;
  if (lost >= 0.5) return `${who} costs ${perHour(lost)} shirts an hour: ${perHour(free.output_per_hour)} without it.`;
  if (extraMoves > 0) return `${who} costs nothing in output, but takes ${plural(extraMoves, "more move")}.`;
  return `${who} costs nothing.`;
}

/** Names while the sentence stays readable; past three, a count (the fact box beside it lists everyone). */
function keptWho(names: string[]): string {
  return names.length <= 3 ? joinNames(names) : `these ${names.length} people`;
}

/** The situation in a few lines, set like the fact box beside a report's headline. */
function FactBox({ response, absentNames, keptNames }: { response: PlanResponse; absentNames: string[]; keptNames: string[] }) {
  const best = response.optimized.metrics;
  const slowest = best.capacities.find((c) => c.operation_id === best.bottleneck_operation_id);
  const facts: [string, string, boolean?][] = [
    ["Absent", absentNames.length > 0 ? joinNames(absentNames) : "Nobody", absentNames.length > 0],
    ["Moves", String(response.optimized.moves.length)],
    ...(keptNames.length > 0 ? [["Kept in place", joinNames(keptNames)] as [string, string]] : []),
    ["Slowest step", slowest ? slowest.name : "None"],
    ["Line efficiency", percent(best.line_efficiency)],
    ["Speeds", speedsText(response.learning)],
  ];
  return (
    <dl className="border-t border-ink text-sm">
      {facts.map(([term, value, warn]) => (
        <div key={term} className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 border-b border-hairline py-2.5">
          <dt className="text-muted">{term}</dt>
          <dd className={warn ? "text-alert-ink" : ""}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Where the speeds behind the plan come from, for the whole line (never per person). */
function speedsText(learning: LearningSummary): string {
  if (learning.hours_used === 0) return "From the line file. Saved hours will correct them.";
  const days = learning.days > 1 ? ` over ${learning.days} days` : "";
  return `Learned from ${plural(learning.hours_used, "counted hour")}${days}`;
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const numberWord = (n: number) => WORDS[n] ?? String(n);

/** Top of the profile's scale: the tallest column of any plan, rounded up to the next 50. */
function scaleTop(response: PlanResponse): number {
  const views: PlanView[] = ["usual_full_line", "usual_after_absence", "quick_fix", "optimized"];
  const tallest = Math.max(...views.flatMap((v) => metricsFor(response, v).capacities.map((c) => c.capacity)));
  return Math.max(100, Math.ceil(tallest / 50) * 50);
}

function useOnScreen(ref: RefObject<HTMLElement | null>) {
  const [onScreen, setOnScreen] = useState(true);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry?.isIntersecting ?? true));
    observer.observe(element);
    return () => observer.disconnect();
  });
  return onScreen;
}

/**
 * True while a scroll area has more content below what is shown. Only the
 * laptop layout scrolls the moves column, so on a phone this stays false.
 * Runs after every render because the content changes with each new plan.
 */
function useMoreBelow(ref: RefObject<HTMLElement | null>) {
  const [more, setMore] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => setMore(element.scrollTop + element.clientHeight < element.scrollHeight - 4);
    update();
    element.addEventListener("scroll", update, { passive: true });
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => {
      element.removeEventListener("scroll", update);
      observer.disconnect();
    };
  });
  return more;
}

function ResultSkeleton() {
  return (
    <div className="animate-pulse" aria-label="Finding the best plan">
      <div className="h-4 w-40 bg-wash" />
      <div className="mt-5 h-36 w-72 max-w-full bg-wash" />
      <div className="mt-8 h-4 w-96 max-w-full bg-wash" />
      <div className="mt-16 h-28 border-t border-hairline bg-wash/60" />
    </div>
  );
}

function Skeleton() {
  return <ResultSkeleton />;
}
