import { Check } from "@phosphor-icons/react";
import type { Outlook } from "../api/types";
import { count, dayLabel } from "../lib/format";

/** A promise is safe when 9 in 10 futures keep it (the backend's PROMISE_PERCENT). */
const SAFE = 0.9;

interface Props {
  outlook: Outlook;
  quantity: number;
  shipDate: string;
}

/**
 * What to tell the buyer. If 9 in 10 futures are sewn in time, the ship date is safe.
 * If not: the most shirts that are safe for that date, and the earliest safe date for all of them.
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

  return (
    <div className="max-w-[60ch] border-l-2 border-alert pl-4">
      <p className="text-[15px] font-semibold">Not safe to promise {dayLabel(shipDate)}</p>
      <p className="mt-0.5 text-[15px]">
        {options.length > 0
          ? `To be 9 in 10 sure, promise ${options.join(", or ")}.`
          : "At this pace it isn't likely to be sewn within a year."}
      </p>
    </div>
  );
}
