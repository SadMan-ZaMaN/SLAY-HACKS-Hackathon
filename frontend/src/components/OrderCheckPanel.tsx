import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { OrderCheck, OrderRecord } from "../api/types";
import { chance, count, dayLabel } from "../lib/format";
import { Notice } from "./Notice";
import { PromiseNote } from "./PromiseNote";

interface Props {
  day: string;
  /** The overtime chosen above: the check uses it too. */
  overtime: number;
  current: OrderRecord;
}

const INPUT = "w-full border border-field bg-ground px-3 py-2.5 font-mono text-[17px] focus:border-ink focus:outline-none aria-[invalid=true]:border-alert";

/**
 * "Can we take this order?" A buyer asks for some shirts by a date; the answer plays
 * it out after what's left of the current order, in the same futures. Nothing is saved.
 */
export function OrderCheckPanel({ day, overtime, current }: Props) {
  const [quantity, setQuantity] = useState("");
  const [shipDate, setShipDate] = useState("");
  const [tried, setTried] = useState(false);
  const [asked, setAsked] = useState<{ quantity: number; shipDate: string } | null>(null);
  const [result, setResult] = useState<OrderCheck | null>(null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<ReactNode>(null);

  const quantityProblem = /^\d+$/.test(quantity) && Number(quantity) >= 1 && Number(quantity) <= 1_000_000 ? null : "A whole number of shirts.";
  const dateProblem = shipDate === "" ? "Choose the ship date." : shipDate <= day ? "Choose a day after today." : null;

  // Ask again whenever the question or the overtime changes. The last answer stays, dimmed, until the new one arrives.
  useEffect(() => {
    if (!asked) return;
    const controller = new AbortController();
    setLoading(true);
    setProblem(null);
    api
      .checkOrder(day, asked.quantity, asked.shipDate, overtime, controller.signal)
      .then((answer) => {
        setResult(answer);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setProblem(error instanceof ApiError ? <span lang={error.lang}>{error.message}</span> : "Try again.");
        setLoading(false);
      });
    return () => controller.abort();
  }, [asked, overtime, day]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setTried(true);
    if (quantityProblem || dateProblem) return;
    setAsked({ quantity: Number(quantity), shipDate });
  }

  return (
    <section aria-labelledby="check-title">
      <h2 id="check-title" className="heading">
        Can we take another order?
      </h2>
      <p className="mt-1 max-w-[60ch] text-sm text-muted">
        A buyer asks for more shirts by a date. The line sews them after {current.reference}, in the same futures as above
        {overtime > 0 ? `, with ${overtime} hour${overtime === 1 ? "" : "s"} of overtime a day` : ""}. Nothing is saved.
      </p>

      <form onSubmit={submit} noValidate className="mt-6 grid max-w-xl gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-start">
        <div>
          <label htmlFor="check-quantity" className="block text-[15px] font-medium">
            Shirts
          </label>
          <input
            id="check-quantity"
            className={`mt-2 ${INPUT}`}
            value={quantity}
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={tried && quantityProblem !== null}
            aria-describedby={tried && quantityProblem ? "check-quantity-error" : undefined}
            onChange={(e) => setQuantity(e.target.value.replace(/[\s,]/g, ""))}
          />
          {tried && quantityProblem && (
            <p id="check-quantity-error" className="mt-1.5 text-[13px] text-alert-ink">
              {quantityProblem}
            </p>
          )}
        </div>
        <div>
          <label htmlFor="check-ship-date" className="block text-[15px] font-medium">
            Ship date
          </label>
          <input
            id="check-ship-date"
            type="date"
            className={`mt-2 ${INPUT}`}
            value={shipDate}
            min={day}
            aria-invalid={tried && dateProblem !== null}
            aria-describedby={tried && dateProblem ? "check-ship-date-error" : undefined}
            onChange={(e) => setShipDate(e.target.value)}
          />
          {tried && dateProblem && (
            <p id="check-ship-date-error" className="mt-1.5 text-[13px] text-alert-ink">
              {dateProblem}
            </p>
          )}
        </div>
        <button
          type="submit"
          className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash sm:mt-[1.875rem]"
        >
          Check
        </button>
      </form>

      <div className="mt-8" aria-live="polite">
        {problem && <Notice title="Couldn't check the order">{problem}</Notice>}
        {result && asked && <Answer result={result} current={current} busy={loading} />}
      </div>
    </section>
  );
}

function Answer({ result, current, busy }: { result: OrderCheck; current: OrderRecord; busy: boolean }) {
  const start =
    result.queued_behind > 0 && result.starts_typical
      ? `It starts when ${current.reference} is done (${count(result.queued_behind)} shirts still to sew), typically on ${dayLabel(result.starts_typical)}.`
      : "Nothing is ahead of it, so it can start today.";
  const finish = result.finish_typical ? ` Half the futures finish it by ${dayLabel(result.finish_typical)}.` : "";

  return (
    <div className={`transition-opacity ${busy ? "opacity-60" : ""}`} aria-busy={busy}>
      <p className="font-mono text-[clamp(3rem,8vw,4.5rem)] leading-[0.9] font-medium tracking-[-0.06em]">{chance(result.chance_on_time, true)}</p>
      <p className="mt-4 max-w-[60ch] text-lg">
        chance that {count(result.quantity)} shirts are sewn by {dayLabel(result.sew_by)}, in time to ship on {dayLabel(result.ship_date)}.
      </p>
      <p className="mt-1 max-w-[60ch] text-muted">
        {start}
        {finish}
      </p>
      <div className="mt-6">
        <PromiseNote outlook={result} quantity={result.quantity} shipDate={result.ship_date} />
      </div>
      <p className="mt-6 text-[13px] text-muted">
        {result.what_ifs
          .map(
            (w) =>
              `${w.overtime_hours === 0 ? "No overtime" : `${w.overtime_hours} h overtime`}: ${chance(w.chance_on_time)}${w.within_yearly_limit ? "" : " (over the yearly limit)"}`,
          )
          .join(" · ")}
      </p>
    </div>
  );
}
