import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api } from "../api/client";
import type { DayRecord, PlanResponse } from "../api/types";
import { AttendanceList } from "../components/AttendanceList";
import { LineProfile } from "../components/LineProfile";
import { MovesPanel } from "../components/MovesPanel";
import { Notice } from "../components/Notice";
import { PageSkeleton } from "../components/PageSkeleton";
import { OutputComparison, metricsFor, type PlanView } from "../components/OutputComparison";
import { PrintSheetButton } from "../components/PrintSheetButton";
import { RetryButton } from "../components/RetryButton";
import { StartDayButton } from "../components/StartDayButton";
import { useLineData, type LineData } from "../hooks/useLineData";
import { usePlan } from "../hooks/usePlan";
import { useTweenedNumber } from "../hooks/useTweenedNumber";
import { joinNames, percent, perHour, plural } from "../lib/format";
import { useText } from "../lib/i18n";
import { samePlan } from "../lib/plans";

/** Before today is started, the page opens mid-use: a realistic morning with three people absent. */
const SAMPLE_ABSENT = ["W08", "W17", "W32"];

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const numberWord = (n: number) => WORDS[n] ?? String(n);

const EN = {
  viewTitles: {
    usual_full_line: "A normal day, step by step",
    usual_after_absence: "If nobody moves, step by step",
    quick_fix: "The quick fix, step by step",
    optimized: "This plan, step by step",
  } as Record<PlanView, string>,
  cantLoad: "Can't load the line",
  pageTitle: "Morning plan for Line A",
  todaysResult: "Today's result",
  theLine: "The line",
  letKeptMove: "Let someone kept in place move first: this plan stops the line.",
  allowMoves: "Allow more moves first: this plan stops the line.",
  cantRunTitle: "The line can't run with these people",
  noPlanTitle: "No plan right now",
  cantRunBody: (message: string) => `${message}. Mark someone in, or train a backup for that step.`,
  cantRunShort: "The line can't run.",
  shirtsAnHour: "shirts an hour",
  recalculating: "Recalculating…",
  moves: (n: number) => plural(n, "move"),
  bestPlan: "Best plan for today",
  aStep: "a step",
  stoppedByKept: (names: string[], step: string) =>
    `With ${names.length <= 3 ? joinNames(names) : `these ${names.length} people`} kept in place, nobody can cover ${step}. ${
      names.length === 1 ? `Let ${names[0]} move.` : "Let one of them move."
    }`,
  cantRestart: (moves: number) => `With only ${plural(moves, "move")} the line can't restart. Allow more moves on the slider below.`,
  everyoneIn: (moves: number, gain: string) =>
    `Everyone is in. With ${plural(moves, "move")}, the line makes ${gain} more an hour than in its usual seats.`,
  absent: (n: number) => (n === 1 ? "One person is absent." : `${numberWord(n)} people are absent.`),
  wouldStop: "Without changes the line would stop.",
  wouldMake: (output: string) => `Without changes it would make ${output} an hour.`,
  beatsQuick: (gain: string, moves: number) => `This plan makes ${gain} more an hour than the quick fix, with ${plural(moves, "move")}.`,
  matchesQuick: (moves: number) => `This plan matches the quick fix, with ${plural(moves, "move")}.`,
  quickWins: (gain: string, quickMoves: number) =>
    `The quick fix makes ${gain} more here because it uses ${plural(quickMoves, "move")}. Allow more moves to beat it.`,
  keepCost: (names: string[], lost: string, extraMoves: number, without: string) => {
    const who = `Keeping ${names.length <= 3 ? joinNames(names) : `these ${names.length} people`} in place`;
    if (lost !== "0" && extraMoves > 0) return `${who} costs ${lost} shirts an hour and ${plural(extraMoves, "more move")}.`;
    if (lost !== "0") return `${who} costs ${lost} shirts an hour: ${without} without it.`;
    if (extraMoves > 0) return `${who} costs nothing in output, but takes ${plural(extraMoves, "more move")}.`;
    return `${who} costs nothing.`;
  },
  rushed: "This small demo server ran out of time, so a better plan may exist.",
  facts: {
    absent: "Absent",
    nobody: "Nobody",
    moves: "Moves",
    kept: "Kept in place",
    slowest: "Slowest step",
    none: "None",
    efficiency: "Line efficiency",
    speeds: "Speeds",
  },
  speedsFromFile: "From the line file. Saved hours will correct them.",
  speedsLearned: (hours: number, days: number) => `Learned from ${plural(hours, "counted hour")}${days > 1 ? ` over ${days} days` : ""}`,
  findingPlan: "Finding the best plan",
  joinNames: (names: string[]) => joinNames(names),
  stepName: (id: number) => `Step ${id}`,
  and: " and ",
};

/** Bangla. Names take a case ending after a hyphen ("Karim-কে"), the usual way with names in Latin letters. */
const BN: typeof EN = {
  viewTitles: {
    usual_full_line: "সাধারণ দিন, ধাপে ধাপে",
    usual_after_absence: "কাউকে না সরালে, ধাপে ধাপে",
    quick_fix: "চটজলদি সমাধান, ধাপে ধাপে",
    optimized: "এই প্ল্যান, ধাপে ধাপে",
  },
  cantLoad: "লাইনের তথ্য আনা যাচ্ছে না",
  pageTitle: "লাইন A-এর সকালের প্ল্যান",
  todaysResult: "আজকের ফল",
  theLine: "লাইন",
  letKeptMove: "আগে জায়গায় রাখা কাউকে সরাতে দিন: এই প্ল্যানে লাইন থেমে যায়।",
  allowMoves: "আগে আরও বদলের অনুমতি দিন: এই প্ল্যানে লাইন থেমে যায়।",
  cantRunTitle: "এই লোকজন দিয়ে লাইন চলবে না",
  noPlanTitle: "এখন কোনো প্ল্যান নেই",
  cantRunBody: (message: string) => `${message}। কাউকে উপস্থিত দেখান, অথবা ওই ধাপের জন্য একজন বিকল্প কর্মী তৈরি করুন।`,
  cantRunShort: "লাইন চলবে না।",
  shirtsAnHour: "শার্ট প্রতি ঘণ্টায়",
  recalculating: "আবার হিসাব হচ্ছে…",
  moves: (n: number) => `${n}টি বদল`,
  bestPlan: "আজকের সেরা প্ল্যান",
  aStep: "একটি ধাপ",
  stoppedByKept: (names: string[], step: string) =>
    `${names.length <= 3 ? joinNames(names, "bn") : `এই ${names.length} জন`} জায়গায় থাকলে ${step} করার কেউ থাকে না। ${
      names.length === 1 ? `${names[0]}-কে সরাতে দিন।` : "তাঁদের একজনকে সরাতে দিন।"
    }`,
  cantRestart: (moves: number) => `মাত্র ${moves}টি বদলে লাইন আবার চালু হয় না। নিচের স্লাইডারে আরও বদলের অনুমতি দিন।`,
  everyoneIn: (moves: number, gain: string) => `সবাই উপস্থিত। ${moves}টি বদলে লাইন নিয়মিত জায়গার চেয়ে ঘণ্টায় ${gain}টি বেশি বানায়।`,
  absent: (n: number) => (n === 1 ? "একজন অনুপস্থিত।" : `${n} জন অনুপস্থিত।`),
  wouldStop: "কিছু না বদলালে লাইন থেমে যেত।",
  wouldMake: (output: string) => `কিছু না বদলালে ঘণ্টায় ${output}টি হতো।`,
  beatsQuick: (gain: string, moves: number) => `এই প্ল্যান চটজলদি সমাধানের চেয়ে ঘণ্টায় ${gain}টি বেশি বানায়, ${moves}টি বদলে।`,
  matchesQuick: (moves: number) => `এই প্ল্যান চটজলদি সমাধানের সমান বানায়, ${moves}টি বদলে।`,
  quickWins: (gain: string, quickMoves: number) =>
    `এখানে চটজলদি সমাধান ঘণ্টায় ${gain}টি বেশি বানায়, কারণ তাতে ${quickMoves}টি বদল লাগে। এর চেয়ে ভালো করতে আরও বদলের অনুমতি দিন।`,
  keepCost: (names: string[], lost: string, extraMoves: number, without: string) => {
    const who = `${names.length <= 3 ? `${joinNames(names, "bn")}-কে` : `এই ${names.length} জনকে`} জায়গায় রাখলে`;
    if (lost !== "0" && extraMoves > 0) return `${who} ঘণ্টায় ${lost}টি শার্ট কম হয়, আর ${extraMoves}টি বদল বেশি লাগে।`;
    if (lost !== "0") return `${who} ঘণ্টায় ${lost}টি শার্ট কম হয়: না রাখলে ${without}টি।`;
    if (extraMoves > 0) return `${who} উৎপাদন কমে না, তবে ${extraMoves}টি বদল বেশি লাগে।`;
    return `${who} কিছুই কমে না।`;
  },
  rushed: "এই ছোট ডেমো সার্ভারের সময় শেষ হয়ে গেছে, তাই এর চেয়ে ভালো প্ল্যান থাকতে পারে।",
  facts: {
    absent: "অনুপস্থিত",
    nobody: "কেউ না",
    moves: "বদল",
    kept: "জায়গায় রাখা",
    slowest: "সবচেয়ে ধীর ধাপ",
    none: "নেই",
    efficiency: "লাইনের দক্ষতা",
    speeds: "গতি",
  },
  speedsFromFile: "লাইন ফাইল থেকে। সেভ করা ঘণ্টাগুলো এগুলো ঠিক করে নেবে।",
  speedsLearned: (hours: number, days: number) => `${hours}টি গোনা ঘণ্টা থেকে শেখা${days > 1 ? `, ${days} দিনে` : ""}`,
  findingPlan: "সেরা প্ল্যান খোঁজা হচ্ছে",
  joinNames: (names: string[]) => joinNames(names, "bn"),
  stepName: (id: number) => `ধাপ ${id}`,
  and: " ও ",
};

const TEXT = { en: EN, bn: BN };

export function MorningPlan() {
  const { data, error: loadError, retry } = useLineData();
  const t = useText(TEXT);

  if (loadError) {
    return (
      <Notice title={t.cantLoad} action={<RetryButton onClick={retry} />}>
        {loadError}
      </Notice>
    );
  }
  if (!data) return <PageSkeleton />;
  return <MorningPlanReady data={data} />;
}

/** The page once the line and today's saved day are known, so its state can start from them. */
function MorningPlanReady({ data }: { data: LineData }) {
  const t = useText(TEXT);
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
  const opName = (id: number) => style.operations.find((op) => op.id === id)?.name ?? t.stepName(id);
  const usualJob = (workerId: string) =>
    Object.keys(overview.line.standard_plan.allocations[workerId] ?? {})
      .map((id) => opName(Number(id)))
      .join(t.and);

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
    : kept.length > 0 ? t.letKeptMove
    : t.allowMoves;
  const problem = error
    ? {
        title: error.status === 409 ? t.cantRunTitle : t.noPlanTitle,
        body: error.status === 409 ? t.cantRunBody(error.message) : error.message,
      }
    : null;
  const fade = `transition-opacity duration-200 ${loading ? "opacity-60" : ""}`;

  return (
    <div>
      <h1 className="sr-only">{t.pageTitle}</h1>

      {problem ? (
        <div className="max-w-2xl">
          <Notice title={problem.title}>{problem.body}</Notice>
        </div>
      ) : !response ? (
        <PageSkeleton label={t.findingPlan} />
      ) : (
        <>
          <section aria-label={t.todaysResult} className={fade}>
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

          <section aria-label={t.theLine} className={`mt-16 lg:mt-24 ${fade}`}>
            <LineProfile
              title={t.viewTitles[view]}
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
          data-bottom-bar
          className={`fixed inset-x-0 bottom-0 z-10 border-t px-5 py-3 backdrop-blur transition-transform duration-200 lg:hidden ${
            problem ? "border-alert bg-alert-soft/95" : "border-hairline bg-ground/95"
          } ${heroOnScreen && !problem ? "translate-y-full" : ""}`}
          aria-hidden={heroOnScreen && !problem}
        >
          {problem ? (
            <p className="text-sm">
              <span className="font-medium text-alert-ink">{t.cantRunShort}</span> {error?.message}
            </p>
          ) : (
            response && (
              <div className="flex items-baseline justify-between gap-4">
                <p>
                  <span className="font-mono text-[30px] leading-none font-medium tracking-[-0.05em]">{perHour(response.optimized.metrics.output_per_hour)}</span>{" "}
                  <span className="font-medium">{t.shirtsAnHour}</span>
                </p>
                <p className="text-[13px] text-muted">{loading ? t.recalculating : t.moves(response.optimized.moves.length)}</p>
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
  const t = useText(TEXT);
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
    const stopped = best.capacities.find((c) => c.operation_id === best.bottleneck_operation_id)?.name ?? t.aStep;
    summary = t.stoppedByKept(keptNames, stopped);
  } else if (best.output_per_hour === 0) {
    summary = t.cantRestart(maxMoves ?? moves);
  } else if (absentCount === 0) {
    summary = t.everyoneIn(moves, perHour(best.output_per_hour - normal));
  } else {
    const without = usualAfter === 0 ? t.wouldStop : t.wouldMake(perHour(usualAfter));
    let versusQuick: string;
    if (gainOverQuick >= 0.5) versusQuick = t.beatsQuick(perHour(gainOverQuick), moves);
    else if (gainOverQuick > -0.5) versusQuick = t.matchesQuick(moves);
    else if (response.optimized.rushed) versusQuick = ""; // not the move limit's fault
    else versusQuick = t.quickWins(perHour(-gainOverQuick), quickMoves);
    summary = `${t.absent(absentCount)} ${without} ${versusQuick}`.trimEnd();
  }
  if (response.optimized.rushed) summary += ` ${t.rushed}`;
  if (best.output_per_hour > 0 && response.if_nobody_kept) {
    // What keeping people in place costs, in output and in moves: the supervisor decides, knowing both.
    const free = response.if_nobody_kept;
    const lost = free.output_per_hour - best.output_per_hour;
    summary += ` ${t.keepCost(keptNames, lost >= 0.5 ? perHour(lost) : "0", moves - free.moves, perHour(free.output_per_hour))}`;
  }

  return (
    <div>
      <p className="label-mono text-muted">
        {t.bestPlan}
        {loading && <span> · {t.recalculating}</span>}
      </p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-2">
        <span className="font-mono text-[clamp(5.5rem,13vw,8.75rem)] leading-[0.85] font-medium tracking-[-0.07em]">{perHour(shown)}</span>
        <span className="text-[clamp(1.5rem,2.6vw,1.875rem)] leading-none font-medium font-stretch-[90%]">{t.shirtsAnHour}</span>
      </p>
      <p className="mt-7 max-w-[52ch] text-lg text-muted">{summary}</p>
    </div>
  );
}

/** The situation in a few lines, set like the fact box beside a report's headline. */
function FactBox({ response, absentNames, keptNames }: { response: PlanResponse; absentNames: string[]; keptNames: string[] }) {
  const t = useText(TEXT);
  const best = response.optimized.metrics;
  const slowest = best.capacities.find((c) => c.operation_id === best.bottleneck_operation_id);
  const learning = response.learning;
  const facts: [string, string, boolean?][] = [
    [t.facts.absent, absentNames.length > 0 ? t.joinNames(absentNames) : t.facts.nobody, absentNames.length > 0],
    [t.facts.moves, String(response.optimized.moves.length)],
    ...(keptNames.length > 0 ? [[t.facts.kept, t.joinNames(keptNames)] as [string, string]] : []),
    [t.facts.slowest, slowest ? slowest.name : t.facts.none],
    [t.facts.efficiency, percent(best.line_efficiency)],
    // Where the speeds behind the plan come from, for the whole line (never per person).
    [t.facts.speeds, learning.hours_used === 0 ? t.speedsFromFile : t.speedsLearned(learning.hours_used, learning.days)],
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

