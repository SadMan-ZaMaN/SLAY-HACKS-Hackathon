import { useState, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { LinePlan } from "../api/types";
import { localIsoDate } from "../lib/format";
import { useText } from "../lib/i18n";

interface Props {
  plan: LinePlan;
  /** True while a new plan is being worked out: wait for it rather than print the old one. */
  busy: boolean;
  /** Why printing makes no sense right now, if it doesn't. */
  unavailable: string | null;
  /** The main next step (filled button) or one choice among others (outlined). */
  primary: boolean;
}

const EN = {
  failed: "Couldn't make the sheet. Try again.",
  about: "One A4 page with today's seats. The line writes each hour's count on it.",
  preparing: "Preparing the sheet…",
  print: "Print hourly sheet",
};

const BN: typeof EN = {
  failed: "শিট বানানো গেল না। আবার চেষ্টা করুন।",
  about: "আজকের জায়গাগুলো নিয়ে এক পাতার A4 শিট, ইংরেজিতে। লাইন প্রতি ঘণ্টার গোনা এতে লেখে।",
  preparing: "শিট তৈরি হচ্ছে…",
  print: "ঘণ্টার শিট প্রিন্ট করুন",
};

const TEXT = { en: EN, bn: BN };

type Status = { kind: "idle" } | { kind: "working" } | { kind: "failed"; message: string };

/** Downloads today's hourly production sheet for the plan on screen, ready to print. */
export function PrintSheetButton({ plan, busy, unavailable, primary }: Props) {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const t = useText(TEXT);

  async function download() {
    setStatus({ kind: "working" });
    const day = localIsoDate();
    try {
      saveFile(await api.sheet({ plan, day }), `hourly-sheet-${day}.pdf`);
      setStatus({ kind: "idle" });
    } catch (error) {
      setStatus({ kind: "failed", message: error instanceof ApiError ? error.message : t.failed });
    }
  }

  let note: ReactNode = t.about;
  if (unavailable) note = unavailable;
  if (status.kind === "failed") note = <span className="text-alert-ink">{status.message}</span>;

  return (
    <div>
      <button
        type="button"
        onClick={download}
        disabled={busy || unavailable !== null || status.kind === "working"}
        className={`w-full cursor-pointer border border-ink px-4 py-3 text-[15px] font-medium transition-opacity disabled:cursor-default disabled:opacity-50 ${
          primary ? "bg-ink text-ground hover:opacity-90" : "text-ink hover:bg-wash"
        }`}
      >
        {status.kind === "working" ? t.preparing : t.print}
      </button>
      <p className="mt-2 text-[13px] text-muted" aria-live="polite">
        {note}
      </p>
    </div>
  );
}

/** Hands a file to the browser as a download. */
function saveFile(file: Blob, filename: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  // Give the browser a moment to start the download before freeing the memory.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
