import { useEffect, useState, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { CalibrationRun, LineOverview, SafeguardsReport } from "../api/types";
import { Notice } from "../components/Notice";
import { PageSkeleton } from "../components/PageSkeleton";
import { UsedOf } from "../components/OvertimeToday";
import { RetryButton } from "../components/RetryButton";
import { clockTime, count, dayLabel, joinNames, localIsoDate, percent, perHour, plural } from "../lib/format";

const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";

/**
 * Every limit the app keeps, whatever the order needs: what it is, why it's there, and how it
 * stands today. The state comes from the server when the page opens, nothing is typed in here.
 */
export function Safeguards() {
  const [day] = useState(() => localIsoDate());
  const [report, setReport] = useState<SafeguardsReport | null>(null);
  const [overview, setOverview] = useState<LineOverview | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    Promise.all([api.safeguards(day, controller.signal), api.line()])
      .then(([answer, line]) => {
        setReport(answer);
        setOverview(line);
      })
      .catch((e: unknown) => {
        if (!isAbort(e)) setError(e instanceof ApiError ? <span lang={e.lang}>{e.message}</span> : String(e));
      });
    return () => controller.abort();
  }, [day, attempt]);

  if (error) {
    return (
      <Notice title="Can't load the safeguards" action={<RetryButton onClick={() => setAttempt((n) => n + 1)} />}>
        {error}
      </Notice>
    );
  }
  if (!report || !overview) return <PageSkeleton />;

  const name = (id: string) => overview.line.workers.find((w) => w.id === id)?.name ?? id;
  const hourLabel = (hour: number) => overview.hour_labels[hour] ?? `hour ${hour + 1}`;

  return (
    <div>
      <p className="label-mono text-muted">Safeguards</p>
      <h1 className="mt-4 max-w-[20ch] text-[clamp(2.25rem,5vw,3.5rem)] leading-[1.02] font-semibold tracking-[-0.02em] font-stretch-[85%]">
        What the app won't do, whatever the order needs
      </h1>
      <p className="mt-5 max-w-[60ch] text-lg text-muted">
        Five limits, each with why it's there and how it stands today. Checked when this page opened, {dayLabel(report.day)}.
      </p>

      <ol className="mt-12 border-t border-ink">
        <Safeguard
          number={1}
          title="Overtime within the law"
          rule="Never plans more than 2 hours of overtime a day, and won't offer overtime the year can't take. Overtime past a limit is still saved, and shown in red."
          why="The Labour Act, 2006: 2 hours a day, 60 hours a week in all, and 56 a week on average over a year. Long days wear people out, and tired hours make less."
        >
          <OvertimeState report={report} />
        </Safeguard>

        <Safeguard
          number={2}
          title="Targets the line can make"
          rule="Every target is what a plan can make with the people present. A daily need above the most the line can make is never shown as a target."
          why="A target nobody can reach is missed every day, and the people get the blame for an arithmetic mistake."
        >
          <TargetState report={report} />
        </Safeguard>

        <Safeguard
          number={3}
          title="A person approves every plan"
          rule="The optimizer only suggests. Nothing changes on the line until the supervisor presses Start the day or Accept, and any move can be refused with Don't move."
          why="The supervisor knows the people. The optimizer only knows their speeds."
        >
          <ApprovalState report={report} name={name} hourLabel={hourLabel} />
        </Safeguard>

        <Safeguard
          number={4}
          title="Nobody ranked"
          rule="Each person's speed stays on the server, inside the plans. The screens show steps and plans, never a person's speed, and say which step was slow, never who."
          why="A ranking turns a planning tool into a watching tool. And a step's count can't tell apart the people who share it."
        >
          <RankingState report={report} />
        </Safeguard>

        <Safeguard
          number={5}
          title="Honest chances"
          rule="The forecast gives a chance, not a promise, and says what is safe to promise: what 9 in 10 futures manage."
          why="A manager gives a buyer a date from it. If “90%” comes true only 70% of the time, promises break."
          stateLabel="Last check"
        >
          <CalibrationState report={report} />
        </Safeguard>
      </ol>
    </div>
  );
}

function Safeguard({
  number,
  title,
  rule,
  why,
  stateLabel = "Today",
  children,
}: {
  number: number;
  title: string;
  rule: string;
  why: string;
  stateLabel?: string;
  children: ReactNode;
}) {
  return (
    <li className="grid gap-x-12 gap-y-6 border-b border-hairline py-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:py-11">
      <div className="flex gap-4 sm:gap-6">
        <span className="pt-1.5 font-mono text-[13px] text-muted tabular-nums" aria-hidden="true">
          {String(number).padStart(2, "0")}
        </span>
        <div className="min-w-0">
          <h2 className="heading">{title}</h2>
          <p className="mt-3 text-[15px] leading-relaxed">{rule}</p>
          <p className="mt-2 text-[15px] leading-relaxed text-muted">{why}</p>
        </div>
      </div>
      <div className="min-w-0 pl-9 sm:pl-11 lg:pl-0">
        <p className="label-mono text-muted">{stateLabel}</p>
        <div className="mt-3">{children}</div>
      </div>
    </li>
  );
}

/** A line of state: plain, or chalk red when the safeguard has been broken. */
function State({ alert = false, children }: { alert?: boolean; children: ReactNode }) {
  return <p className={`mt-2 text-[15px] leading-relaxed ${alert ? "text-alert-ink" : ""}`}>{children}</p>;
}

function OvertimeState({ report }: { report: SafeguardsReport }) {
  const year = report.overtime;
  const longDays = year.days_over_daily_limit;
  return (
    <>
      <dl className="grid max-w-md grid-cols-2 gap-6">
        <UsedOf label="Last 52 weeks" used={year.used_this_year} limit={year.yearly_limit} />
        <UsedOf label="Last 7 days" used={year.used_this_week} limit={year.weekly_limit} />
      </dl>
      <div className="mt-3">
        {longDays.length > 0 ? (
          <State alert>
            More than {year.daily_limit} hours on {longDays.length === 1 ? dayLabel(longDays[0] ?? "") : plural(longDays.length, "day")} in the last
            52 weeks.
          </State>
        ) : (
          <State>No day over {year.daily_limit} hours in the last 52 weeks.</State>
        )}
        <State>{plural(year.left_this_year, "hour")} of overtime left for each worker this year.</State>
      </div>
    </>
  );
}

function TargetState({ report }: { report: SafeguardsReport }) {
  const { today, order } = report;
  const tooHigh = today.target_per_hour !== null && today.can_make_per_hour !== null && today.target_per_hour > today.can_make_per_hour + 0.5;
  const beyond = order !== null && order.needed_per_day !== null && order.needed_per_day > order.most_per_day;
  const overtime = order ? (order.most_overtime === 0 ? "with no overtime" : `with ${plural(order.most_overtime, "hour")} of overtime`) : "";

  return (
    <>
      {today.target_per_hour === null || today.can_make_per_hour === null ? (
        <State>No target yet: the day hasn't started.</State>
      ) : (
        <>
          <p className="flex flex-wrap items-baseline gap-x-3">
            <span className={`font-mono text-[28px] leading-none font-medium tracking-[-0.04em] ${tooHigh ? "text-alert-ink" : ""}`}>
              {perHour(today.target_per_hour)}
            </span>
            <span className="text-[15px] text-muted">shirts an hour, today's target</span>
          </p>
          <State alert={tooHigh}>
            {tooHigh
              ? `More than today's plan can make: ${perHour(today.can_make_per_hour)} an hour.`
              : `What today's plan can make with the ${today.present} people in, worked out again just now: ${perHour(today.can_make_per_hour)}.`}
          </State>
        </>
      )}
      {order === null ? (
        <State>No order set.</State>
      ) : order.needed_per_day === null ? (
        <State alert>{order.reference}: no working time is left before it must be sewn.</State>
      ) : (
        <State alert={beyond}>
          {beyond
            ? `${order.reference} needs ${count(order.needed_per_day)} shirts a working day, more than the most a day (${count(order.most_per_day)}, ${overtime}). The order screen shows what to promise instead of a target.`
            : `${order.reference} needs ${count(order.needed_per_day)} shirts a working day. The most a day is ${count(order.most_per_day)}, ${overtime}.`}
        </State>
      )}
    </>
  );
}

function ApprovalState({ report, name, hourLabel }: { report: SafeguardsReport; name: (id: string) => string; hourLabel: (hour: number) => string }) {
  const { today } = report;
  if (!today.started) return <State>No plan in force: the day hasn't started.</State>;
  return (
    <>
      <ul className="max-w-md border-t border-hairline">
        {today.plans.map((plan) => (
          <li key={`${plan.from_hour}-${plan.approved_at}`} className="flex items-baseline justify-between gap-4 border-b border-hairline py-2.5 text-[15px]">
            <span>
              {plan.reason === "morning" ? "Morning plan" : `Change from ${hourLabel(plan.from_hour)}`}
              <span className="text-muted">
                {" "}
                · {plan.reason === "morning" ? "Start the day" : "Accept"}, {clockTime(plan.approved_at)}
              </span>
            </span>
            <span className="shrink-0 font-mono text-[14px] tabular-nums">{perHour(plan.output_per_hour)}/hr</span>
          </li>
        ))}
      </ul>
      <State>
        {today.plans.length === 1 ? "The one plan in force today was" : today.plans.length === 2 ? "Both plans today were" : `All ${today.plans.length} plans today were`}{" "}
        approved by the supervisor.{" "}
        {today.kept.length > 0 ? `Kept in place: ${joinNames(today.kept.map(name))}.` : "Nobody was kept in place."}
      </State>
    </>
  );
}

function RankingState({ report }: { report: SafeguardsReport }) {
  const { api: check } = report;
  return (
    <>
      <p className="flex flex-wrap items-baseline gap-x-3">
        <span className={`font-mono text-[28px] leading-none font-medium tracking-[-0.04em] ${check.speed_fields.length ? "text-alert-ink" : ""}`}>
          {check.speed_fields.length}
        </span>
        <span className="text-[15px] text-muted">of {check.fields} fields the app can send carry a person's speed</span>
      </p>
      {check.speed_fields.length > 0 ? (
        <State alert>Found: {check.speed_fields.join(", ")}. A screen could show or sort people by it.</State>
      ) : (
        <State>Checked just now, on every answer the server can give. The screens' wording is checked by a test on every build.</State>
      )}
    </>
  );
}

const WORLDS: Record<CalibrationRun["world"], string> = {
  steady: "Each day's luck is new, as the forecast assumes",
  streaky: "Good and bad days come in runs, which it doesn't model",
};

function CalibrationState({ report }: { report: SafeguardsReport }) {
  const calibration = report.calibration;
  if (!calibration) return <State>Not checked yet. Run npm run forecast:calibrate.</State>;
  const savedDays = [...new Set(calibration.runs.map((r) => r.saved_days))].sort((a, b) => a - b);
  const sure = (world: CalibrationRun["world"]) => topBand(calibration.runs.filter((r) => r.world === world));

  return (
    <>
      <p className="text-[15px] leading-relaxed">
        Chances of 90% and up, where promises are made, came true <span className="font-mono">{sure("steady")}</span> of the time when each day's luck
        is new, and <span className="font-mono">{sure("streaky")}</span> when days come in runs.
      </p>
      <State>
        Checked on {count(calibration.lines)} pretend lines for each case, {dayLabel(calibration.checked_on)}. Chances are grouped in 10 bands
        (0–10%, 10–20%…); a band is off when what came true is further from what was said than luck explains. With 10 bands, one off now and then is
        luck too.
      </State>
      <div className="mt-4 max-w-full overflow-x-auto">
        <table className="w-full border-collapse text-[14px]">
          <caption className="sr-only">Chance bands off, out of bands with orders, by world and by saved days the forecast learned from</caption>
          <thead>
            <tr>
              <td />
              <th scope="colgroup" colSpan={savedDays.length} className="pb-1 text-right text-[13px] font-normal text-muted">
                Bands off, by saved days
              </th>
            </tr>
            <tr className="border-b border-ink">
              <th scope="col" className="py-2 pr-3 text-left font-medium">
                World
              </th>
              {savedDays.map((d) => (
                <th key={d} scope="col" className="w-[4.5rem] py-2 pl-3 text-right font-mono font-medium tabular-nums sm:w-24">
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(Object.keys(WORLDS) as CalibrationRun["world"][]).map((world) => (
              <tr key={world} className="border-b border-hairline align-top">
                <th scope="row" className="py-2.5 pr-3 text-left font-normal">
                  <span className="capitalize">{world}</span>
                  <span className="block text-[13px] leading-snug text-muted">{WORLDS[world]}</span>
                </th>
                {savedDays.map((d) => {
                  const run = calibration.runs.find((r) => r.world === world && r.saved_days === d);
                  return (
                    <td key={d} className="py-2.5 pl-3 text-right">
                      {run ? <RunCell run={run} /> : "–"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[13px] leading-snug text-muted">
        Each cell: bands off, out of bands with orders. In red, each band that was off: the chance it said → how often it came true.
      </p>
    </>
  );
}

/** The 90–100% band's "came true" across runs, e.g. "91–96%". */
function topBand(runs: CalibrationRun[]): string {
  const shares = runs.map((r) => r.bins.at(-1)?.came_true).filter((s): s is number => s !== null && s !== undefined);
  if (shares.length === 0) return "–";
  const low = percent(Math.min(...shares)).replace("%", "");
  const high = percent(Math.max(...shares));
  return low === high.replace("%", "") ? high : `${low}–${high}`;
}

/** "2/10", and each band that was off: what it said → what came true. */
function RunCell({ run }: { run: CalibrationRun }) {
  const used = run.bins.filter((b) => b.orders > 0);
  const off = used.filter((b) => b.honest === false);
  return (
    <>
      <span className="font-mono tabular-nums">
        {off.length}/{used.length}
      </span>
      {off.map((b) => (
        <span key={b.low} className="block font-mono text-[12px] whitespace-nowrap text-alert-ink tabular-nums">
          {percent(b.forecast ?? 0).replace("%", "")}→{percent(b.came_true ?? 0)}
        </span>
      ))}
    </>
  );
}
