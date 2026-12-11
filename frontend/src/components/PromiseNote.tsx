import { Check } from "@phosphor-icons/react";
import type { Forecast, OrderCheck } from "../api/types";
import { count, dayLabel } from "../lib/format";

/** A promise is safe when 9 in 10 futures keep it (the backend's PROMISE_PERCENT). */
const SAFE = 0.9;

interface Props {
  outlook: Forecast | OrderCheck;
  quantity: number;
  shipDate: string;
}

/** True when the order needs more a day than the line can make: then no daily target is shown, only what to promise. */
export function beyondTheLine(outlook: Forecast | OrderCheck): boolean {
  return outlook.needed_per_day !== null && outlook.needed_per_day > outlook.most_per_day;
}

/**
 * What to tell the buyer. If 9 in 10 futures are sewn in time, the ship date is safe.
 * If not: the most shirts that are safe for that date, and the earliest safe date for all of them.
 * If the order needs more a day than the line can make, it says so first: no target can close that gap.
 */
export function PromiseNote({ outlook, quantity, shipDate }: Props) {
  if (outlook.chance_on_time >= SAFE && outlook.finish_late) {
    return (
      <p className="flex max-w-[60ch] items-start gap-2.5 text-[15px]">
        <Check weight="bold" className="mt-1 size-4 shrink-0" aria-hidden="true" />
        <span>
          <span className="font-semibold">Safe to promise.</span> 9 in 10 futures are sewn by {dayLabel(outlook.finish_late)}, in time
          to ship on {dayLabel(shipDate)}.
        </span>
      </p>
    );
  }

  const options = [
    outlook.promise_quantity > 0 ? `${count(outlook.promise_quantity)} shirts for ${dayLabel(shipDate)}` : null,
    outlook.promise_ship_date ? `all ${count(quantity)} for ${dayLabel(outlook.promise_ship_date)}` : null,
  ].filter(Boolean);
  const beyond = beyondTheLine(outlook);

  return (
    <div className="max-w-[60ch] border-l-2 border-alert pl-4">
      <p className="text-[15px] font-semibold">Not safe to promise {dayLabel(shipDate)}</p>
      {beyond && outlook.needed_per_day !== null && (
        <p className="mt-0.5 text-[15px]">
          {needText(outlook, outlook.needed_per_day)} Even with everyone in, no hour lost and {overtimeText(outlook)}, the line's best plan makes{" "}
          {count(outlook.most_per_day)}. No daily target can close that gap.
        </p>
      )}
      <p className="mt-0.5 text-[15px]">
        {options.length > 0
          ? `To be 9 in 10 sure, promise ${options.join(", or ")}.`
          : "At this pace it isn't likely to be sewn within a year."}
        {beyond && " Or give part of the order to another line."}
      </p>
    </div>
  );
}

/** What a day needs. A new order is sewn after the current one, so its need includes what's still to sew of that. */
function needText(outlook: Forecast | OrderCheck, needed: number): string {
  const ahead = "queued_behind" in outlook ? outlook.queued_behind : 0;
  if (ahead > 0) {
    return `With ${count(ahead)} shirts of the current order still to sew first, sewing both by ${dayLabel(outlook.sew_by)} takes ${count(needed)} shirts a working day.`;
  }
  return `It needs ${count(needed)} shirts a working day to be sewn by ${dayLabel(outlook.sew_by)}.`;
}

/** The overtime behind the most a day: the law's daily limit, or less when the year can't take it. */
function overtimeText(outlook: Forecast | OrderCheck): string {
  const dailyLimit = outlook.what_ifs.length - 1;
  const hours = outlook.most_overtime;
  if (hours === dailyLimit) return `${hours} hours of overtime (the most the law allows a day)`;
  if (hours === 0) return "no overtime (any would be over the yearly limit)";
  return `${hours} hour${hours === 1 ? "" : "s"} of overtime (more would be over the yearly limit)`;
}
