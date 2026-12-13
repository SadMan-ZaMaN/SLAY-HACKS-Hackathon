import { useEffect, useState, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { Forecast, OrderRecord } from "../api/types";
import { AssumptionsList } from "../components/AssumptionsList";
import { FinishChart } from "../components/FinishChart";
import { Notice } from "../components/Notice";
import { OrderCheckPanel } from "../components/OrderCheckPanel";
import { OrderForm } from "../components/OrderForm";
import { FIGURE_CELLS } from "../components/OutputComparison";
import { OvertimeChoice } from "../components/OvertimeChoice";
import { PageSkeleton } from "../components/PageSkeleton";
import { PromiseNote, beyondTheLine } from "../components/PromiseNote";
import { RetryButton } from "../components/RetryButton";
import { chance, count, dayLabel, localIsoDate, workingTimeLeft } from "../lib/format";

const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";
/** An error's message, marked with its language: on this English page it may be in Bangla. */
const message = (error: unknown) => (error instanceof ApiError ? <span lang={error.lang}>{error.message}</span> : String(error));

/** The order screen: set the order, then see its chance to ship on time and what would change it. */
export function Order() {
  const [day] = useState(() => localIsoDate());
  // undefined while loading; null when no order has been set yet
  const [order, setOrder] = useState<OrderRecord | null | undefined>(undefined);
  const [error, setError] = useState<ReactNode>(null);
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    api
      .order(controller.signal)
      .then(setOrder)
      .catch((e: unknown) => {
        if (!isAbort(e)) setError(message(e));
      });
    return () => controller.abort();
  }, [attempt]);

  if (error) {
    return (
      <Notice title="Can't load the order" action={<RetryButton onClick={() => setAttempt((n) => n + 1)} />}>
        {error}
      </Notice>
    );
  }
  if (order === undefined) return <PageSkeleton />;
  if (order === null || editing) {
    return (
      <OrderForm
        day={day}
        current={order}
        onSaved={(saved) => {
          setOrder(saved);
          setEditing(false);
          window.scrollTo(0, 0);
        }}
        onCancel={order ? () => setEditing(false) : undefined}
      />
    );
  }
  return <OrderForecast key={order.id} order={order} day={day} onChange={() => setEditing(true)} />;
}

function OrderForecast({ order, day, onChange }: { order: OrderRecord; day: string; onChange: () => void }) {
  const [overtime, setOvertime] = useState(0);
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ReactNode>(null);
  const [attempt, setAttempt] = useState(0);

  // A new forecast when the overtime changes. The last one stays on screen, dimmed, until it arrives.
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .forecast(day, overtime, controller.signal)
      .then((answer) => {
        // Overtime saved since it was chosen can use up the year: then go back to none.
        if (answer.overtime_hours > 0 && !answer.within_yearly_limit) {
          setOvertime(0);
          return;
        }
        setForecast(answer);
        setLoading(false);
      })
      .catch((e: unknown) => {
        if (isAbort(e)) return;
        setError(message(e));
        setLoading(false);
      });
    return () => controller.abort();
  }, [day, overtime, attempt]);

  const retry = <RetryButton onClick={() => setAttempt((n) => n + 1)} />;
  if (!forecast) {
    if (error) {
      return (
        <Notice title="Can't forecast the order" action={retry}>
          {error}
        </Notice>
      );
    }
    return <PageSkeleton label="Working out the forecast" />;
  }

  const f = forecast;
  const sewn = f.remaining === 0;
  const busy = loading && !error;
  const withOvertime = f.overtime_hours > 0 ? `, with ${f.overtime_hours} hour${f.overtime_hours === 1 ? "" : "s"} of overtime a day` : "";
  let spread: string;
  if (!f.finish_typical) spread = "At this pace, most futures don't finish within a year.";
  else if (f.finish_typical === f.finish_late) spread = `9 in 10 futures finish sewing on ${dayLabel(f.finish_typical)}.`;
  else spread = `Half the futures finish sewing by ${dayLabel(f.finish_typical)}; in a bad case (1 in 10), ${f.finish_late ? dayLabel(f.finish_late) : "much later"}.`;

  return (
    <div>
      <h1 className="sr-only">Order {order.reference}</h1>
      {error && (
        <div className="mb-8">
          <Notice title="Can't update the forecast" action={retry}>
            {error}
          </Notice>
        </div>
      )}

      <div className={`transition-opacity ${busy ? "opacity-60" : ""}`} aria-busy={busy}>
        <section aria-label="Will it ship on time?">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
            <p className="label-mono text-muted">
              {order.reference} · {count(order.quantity)} shirts · ships {dayLabel(order.ship_date)}
            </p>
            <button
              type="button"
              onClick={onChange}
              className="hit cursor-pointer text-sm text-muted underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink"
            >
              Change the order
            </button>
          </div>

          <p className="mt-4 font-mono text-[clamp(4.5rem,11vw,7.5rem)] leading-[0.85] font-medium tracking-[-0.07em]">
            {sewn ? "Sewn" : chance(f.chance_on_time, true)}
          </p>
          {sewn ? (
            <p className="mt-7 max-w-[56ch] text-lg">
              All {count(order.quantity)} shirts are sewn ({count(f.made)} counted). Pack them to ship on {dayLabel(order.ship_date)}.
            </p>
          ) : (
            <>
              <p className="mt-7 max-w-[56ch] text-lg">
                {f.working_days_left > 0
                  ? `chance the order is sewn by ${dayLabel(f.sew_by)}${withOvertime}, leaving ${f.packing_days} working days to pack before it ships.`
                  : `chance to ship on time: sewing had to finish by ${dayLabel(f.sew_by)} to leave ${f.packing_days} working days to pack.`}
              </p>
              <p className="mt-2 max-w-[56ch] text-muted">{spread}</p>
            </>
          )}
        </section>

        {!sewn && (
          <>
            <div className="mt-10 max-w-3xl">
              <OvertimeChoice whatIfs={f.what_ifs} year={f.overtime_year} value={overtime} onChange={setOvertime} />
            </div>
            <div className="mt-8">
              <PromiseNote outlook={f} quantity={order.quantity} shipDate={order.ship_date} />
            </div>

            <dl className="mt-14 grid grid-cols-2 border-t border-ink lg:grid-cols-4">
              <Figure cell={0} label="Sewn so far" value={count(f.made)} note={`of ${count(order.quantity)} ordered`} />
              <Figure cell={1} label="Still to sew" value={count(f.remaining)} note={`${workingTimeLeft(f.working_days_left)} left`} />
              {beyondTheLine(f) ? (
                // A need above the most the line can make isn't a target: show what the line can make, and say it isn't enough.
                <Figure cell={2} label="Most a day" value={count(f.most_per_day)} note="Less than the order needs" alert />
              ) : (
                <Figure
                  cell={2}
                  label="Needed a day"
                  value={f.needed_per_day === null ? "–" : count(f.needed_per_day)}
                  note={f.needed_per_day === null ? "No working time is left" : `To sew by ${dayLabel(f.sew_by)}`}
                  alert={f.needed_per_day === null || f.needed_per_day > f.expected_per_day}
                />
              )}
              <Figure
                cell={3}
                label="Usually makes a day"
                value={count(f.expected_per_day)}
                note={f.overtime_hours > 0 ? `With ${f.overtime_hours} h overtime` : "In 8 hours"}
              />
            </dl>

            <div className="mt-16 lg:mt-20">
              <FinishChart days={f.finish_days} runs={f.runs} sewBy={f.sew_by} typical={f.finish_typical} notFinished={f.not_finished} />
            </div>
          </>
        )}

        <div className="mt-10">
          <AssumptionsList assumptions={f.assumptions} />
        </div>
      </div>

      <div className="mt-16 border-t border-hairline pt-10 lg:mt-24">
        <OrderCheckPanel day={day} overtime={overtime} current={order} />
      </div>
    </div>
  );
}

function Figure({ cell, label, value, note, alert = false }: { cell: number; label: string; value: string; note: string; alert?: boolean }) {
  return (
    <div className={`min-w-0 py-4 lg:py-5 ${FIGURE_CELLS[cell]}`}>
      <dt className="text-[15px] text-muted">{label}</dt>
      <dd className={`mt-2 font-mono text-[34px] leading-none font-medium tracking-[-0.05em] lg:text-[42px] ${alert ? "text-alert-ink" : ""}`}>{value}</dd>
      <dd className="mt-3 text-[13px] text-muted">{note}</dd>
    </div>
  );
}
