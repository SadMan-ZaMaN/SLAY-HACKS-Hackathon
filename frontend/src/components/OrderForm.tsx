import { useState, type FormEvent, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { OrderRecord } from "../api/types";
import { Notice } from "./Notice";

interface Props {
  /** Today, YYYY-MM-DD: the usual day to start counting from. */
  day: string;
  /** The order being changed, or null when there isn't one yet. */
  current: OrderRecord | null;
  onSaved: (order: OrderRecord) => void;
  onCancel?: () => void;
}

const MAX_QUANTITY = 1_000_000;
const INPUT =
  "w-full border border-field bg-ground px-3 py-2.5 text-[17px] focus:border-ink focus:outline-none aria-[invalid=true]:border-alert";

/** Set the order the line is sewing: its name, quantity and ship date. Problems show after the first Save. */
export function OrderForm({ day, current, onSaved, onCancel }: Props) {
  const [reference, setReference] = useState(current?.reference ?? "");
  const [quantity, setQuantity] = useState(current ? String(current.quantity) : "");
  const [shipDate, setShipDate] = useState(current?.ship_date ?? "");
  const [startedOn, setStartedOn] = useState(current?.started_on ?? day);
  const [madeBefore, setMadeBefore] = useState(current ? String(current.made_before) : "0");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<ReactNode>(null);

  const wholeNumber = (text: string) => /^\d+$/.test(text);
  const problems = {
    reference: reference.trim() === "" ? "Give the order a name, like its PO number." : null,
    quantity:
      !wholeNumber(quantity) || Number(quantity) < 1 || Number(quantity) > MAX_QUANTITY ? "A whole number of shirts, from 1 to 1,000,000." : null,
    shipDate:
      shipDate === "" ? "Choose the ship date."
      : startedOn !== "" && shipDate <= startedOn ? "The ship date must be after the day counting starts."
      : null,
    startedOn: startedOn === "" ? "Choose the day to count from." : null,
    madeBefore: madeBefore !== "" && !wholeNumber(madeBefore) ? "A whole number, or leave it empty." : null,
  };
  const shown = (key: keyof typeof problems) => (tried ? problems[key] : null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setTried(true);
    if (Object.values(problems).some((p) => p !== null)) return;
    setSaving(true);
    setProblem(null);
    try {
      onSaved(
        await api.setOrder({
          reference: reference.trim(),
          quantity: Number(quantity),
          ship_date: shipDate,
          started_on: startedOn,
          made_before: Number(madeBefore || "0"),
        }),
      );
    } catch (error) {
      setProblem(error instanceof ApiError ? <span lang={error.lang}>{error.message}</span> : "Try again.");
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="max-w-xl">
      <p className="label-mono text-muted">Order</p>
      <h1 className="mt-4 text-[clamp(2rem,5vw,2.75rem)] leading-tight font-semibold font-stretch-[85%]">
        {current ? "Change the order" : "Which order is the line sewing?"}
      </h1>
      <p className="mt-3 text-lg text-muted">
        {current
          ? "The changed order is saved as a new one. The old one stays in the history."
          : "Set it once. The shirts the line finishes are counted from each saved hour, so nobody types them twice."}
      </p>

      <div className="mt-8 flex flex-col gap-6">
        <Field id="reference" label="Order" hint="How the factory names it." error={shown("reference")}>
          <input
            id="reference"
            className={INPUT}
            value={reference}
            maxLength={80}
            placeholder="PO 4471, navy polo"
            autoComplete="off"
            aria-invalid={shown("reference") !== null}
            aria-describedby={describedBy("reference", true, shown("reference"))}
            onChange={(e) => setReference(e.target.value)}
          />
        </Field>

        <div className="grid gap-6 sm:grid-cols-2">
          <Field id="quantity" label="Shirts ordered" error={shown("quantity")}>
            <input
              id="quantity"
              className={`${INPUT} font-mono`}
              value={quantity}
              inputMode="numeric"
              autoComplete="off"
              aria-invalid={shown("quantity") !== null}
              aria-describedby={describedBy("quantity", false, shown("quantity"))}
              onChange={(e) => setQuantity(e.target.value.replace(/[\s,]/g, ""))}
            />
          </Field>
          <Field id="ship-date" label="Ship date" error={shown("shipDate")}>
            <input
              id="ship-date"
              type="date"
              className={`${INPUT} font-mono`}
              value={shipDate}
              min={startedOn || undefined}
              aria-invalid={shown("shipDate") !== null}
              aria-describedby={describedBy("ship-date", false, shown("shipDate"))}
              onChange={(e) => setShipDate(e.target.value)}
            />
          </Field>
        </div>

        <div className="grid gap-6 sm:grid-cols-2">
          <Field id="started-on" label="Count shirts from" hint="Usually today." error={shown("startedOn")}>
            <input
              id="started-on"
              type="date"
              className={`${INPUT} font-mono`}
              value={startedOn}
              aria-invalid={shown("startedOn") !== null}
              aria-describedby={describedBy("started-on", true, shown("startedOn"))}
              onChange={(e) => setStartedOn(e.target.value)}
            />
          </Field>
          <Field id="made-before" label="Already made before then" hint="Shirts sewn before that day." error={shown("madeBefore")}>
            <input
              id="made-before"
              className={`${INPUT} font-mono`}
              value={madeBefore}
              inputMode="numeric"
              autoComplete="off"
              aria-invalid={shown("madeBefore") !== null}
              aria-describedby={describedBy("made-before", true, shown("madeBefore"))}
              onChange={(e) => setMadeBefore(e.target.value.replace(/[\s,]/g, ""))}
            />
          </Field>
        </div>
      </div>

      <div className="mt-6" aria-live="polite">
        {problem && <Notice title="The order wasn't saved">{problem}</Notice>}
      </div>

      <div className="mt-6 flex flex-col gap-3 sm:flex-row">
        <button
          type="submit"
          disabled={saving}
          className="cursor-pointer bg-ink px-5 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-60"
        >
          {saving ? "Saving…" : "Save the order"}
        </button>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            disabled={saving}
            className="cursor-pointer border border-ink px-5 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50"
          >
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

/** The ids of a field's hint and error, as Field writes them, naming only the ones on the page. */
function describedBy(id: string, hint: boolean, error: string | null) {
  return [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
}

function Field({ id, label, hint, error, children }: { id: string; label: string; hint?: string; error: string | null; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="block text-[15px] font-medium">
        {label}
      </label>
      {hint && (
        <p id={`${id}-hint`} className="text-[13px] text-muted">
          {hint}
        </p>
      )}
      <div className="mt-2">{children}</div>
      {error && (
        <p id={`${id}-error`} className="mt-1.5 text-[13px] text-alert-ink">
          {error}
        </p>
      )}
    </div>
  );
}
