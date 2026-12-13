import { ArrowRight } from "@phosphor-icons/react";
import { useState } from "react";
import type { Demo } from "../hooks/useDemo";
import { useText } from "../lib/i18n";
import { Link } from "./Link";

const STORAGE_KEY = "linesathi-demo-guide";

const EN = {
  demo: "Demo",
  steps: "The demo, step by step",
  hints: [
    "Three people are absent this morning, and without moves the line would stop. See the plan that keeps it running, or tap a name to mark someone else absent.",
    "One worker is having a slow day, and the line fell short of its target. See where, and make the change that helps most. Then try a sample photo of the next hour.",
    "Will the order ship on time? See its chance from 5,000 simulated futures, and what overtime would change.",
    "What the app won't do, whatever the order needs, and the state of each limit today.",
  ],
  stepOf: (step: number, of: number) => `Step ${step} of ${of}`,
  next: (page: string) => `Next: ${page}`,
  reset: "Reset demo",
  confirm: "Start the demo over? Everything saved since it opened is forgotten.",
  startOver: "Start over",
  cancel: "Cancel",
  resetting: "Starting over…",
  failed: "Couldn't start the demo over. Try again.",
  hide: "Hide",
  show: "Show the demo guide",
};

const BN: typeof EN = {
  demo: "ডেমো",
  steps: "ডেমো, ধাপে ধাপে",
  hints: [
    "আজ সকালে তিনজন অনুপস্থিত, আর কাউকে না সরালে লাইন থেমে যেত। যে প্ল্যান লাইন চালু রাখে তা দেখুন, অথবা কোনো নামে চাপ দিয়ে আরেকজনকে অনুপস্থিত দেখান।",
    "একজন কর্মীর আজ কাজ ধীর, তাই লাইন লক্ষ্যের চেয়ে কম বানিয়েছে। কোথায় আটকেছে দেখুন, আর যে বদলে সবচেয়ে বেশি লাভ সেটি করুন। তারপর পরের ঘণ্টার একটি নমুনা ছবি দিয়ে দেখুন।",
    "অর্ডার কি সময়মতো যাবে? 5,000টি সম্ভাব্য ভবিষ্যৎ থেকে এর সম্ভাবনা দেখুন, আর ওভারটাইমে কী বদলায়।",
    "অর্ডারে যা-ই লাগুক, অ্যাপ যা করবে না, আর আজ প্রতিটি সীমার অবস্থা।",
  ],
  stepOf: (step: number, of: number) => `ধাপ ${step}/${of}`,
  next: (page: string) => `এরপর: ${page}`,
  reset: "ডেমো আবার শুরু করুন",
  confirm: "ডেমো আবার শুরু করবেন? খোলার পর থেকে যা সেভ হয়েছে সব মুছে যাবে।",
  startOver: "আবার শুরু করুন",
  cancel: "বাতিল",
  resetting: "আবার শুরু হচ্ছে…",
  failed: "ডেমো আবার শুরু করা গেল না। আবার চেষ্টা করুন।",
  hide: "লুকান",
  show: "ডেমো গাইড দেখান",
};

const TEXT = { en: EN, bn: BN };

const TEXT_BUTTON = "hit inline-flex min-h-9 cursor-pointer items-center text-[13px] underline decoration-hairline underline-offset-4 hover:decoration-current disabled:cursor-default disabled:opacity-50";

/** Whether the visitor hid the guide, kept on the phone like the language. */
export function useGuideHidden(): [boolean, (hidden: boolean) => void] {
  const [hidden, setHidden] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === "hidden";
    } catch {
      return false;
    }
  });
  function change(next: boolean) {
    setHidden(next);
    try {
      if (next) localStorage.setItem(STORAGE_KEY, "hidden");
      else localStorage.removeItem(STORAGE_KEY);
    } catch {
      // storage blocked: hidden until the page is closed
    }
  }
  return [hidden, change];
}

interface Props {
  demo: Extract<Demo, { kind: "on" }>;
  onReset: () => void;
  onHide: () => void;
  /** The screens in order, with their names in the language chosen. */
  pages: { path: string; label: string }[];
  /** Which of them is open. */
  current: number;
  /** The page column's width and padding, so the guide lines up with the page. */
  column: string;
}

/**
 * On the public demo only: the four screens as numbered steps, one line on what to try
 * on this one, and the way to the next. A judge sees the whole story in a few minutes
 * without being told where to click first.
 */
export function DemoGuide({ demo, onReset, onHide, pages, current, column }: Props) {
  const t = useText(TEXT);
  const [confirming, setConfirming] = useState(false);
  const next = pages[current + 1];

  return (
    <section aria-label={t.demo} className="border-b border-hairline bg-wash">
      <div className={`${column} py-3`}>
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
          <div className="flex min-w-0 items-center gap-4">
            <span className="label-mono text-ink">{t.demo}</span>
            <ol aria-label={t.steps} className="hidden items-center gap-5 text-[13px] md:flex">
              {pages.map((page, i) => (
                <li key={page.path}>
                  <Link
                    href={page.path}
                    aria-current={i === current ? "step" : undefined}
                    className={`inline-flex min-h-9 items-center gap-1.5 ${i === current ? "font-semibold text-ink" : "text-muted hover:text-ink"}`}
                  >
                    <span className="font-mono">{i + 1}</span>
                    {page.label}
                  </Link>
                </li>
              ))}
            </ol>
            <span className="text-[13px] text-muted md:hidden">{t.stepOf(current + 1, pages.length)}</span>
          </div>

          {confirming && !demo.resetting ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1" role="group" aria-label={t.reset}>
              <span className="text-[13px]">{t.confirm}</span>
              <button
                type="button"
                onClick={() => {
                  setConfirming(false);
                  onReset();
                }}
                className={`${TEXT_BUTTON} font-semibold`}
              >
                {t.startOver}
              </button>
              <button type="button" onClick={() => setConfirming(false)} className={TEXT_BUTTON}>
                {t.cancel}
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-4">
              <button type="button" onClick={() => setConfirming(true)} disabled={demo.resetting} className={TEXT_BUTTON}>
                {demo.resetting ? t.resetting : t.reset}
              </button>
              <button type="button" onClick={onHide} className={TEXT_BUTTON}>
                {t.hide}
              </button>
            </div>
          )}
        </div>

        <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1">
          <p className="max-w-[72ch] text-[15px]">{t.hints[current]}</p>
          {next && (
            <Link href={next.path} className="hit inline-flex min-h-9 items-center gap-1.5 text-[15px] font-medium underline decoration-hairline underline-offset-4 hover:decoration-current">
              {t.next(next.label)}
              <ArrowRight size={14} weight="bold" aria-hidden="true" />
            </Link>
          )}
        </div>
        {demo.failed && (
          <p className="text-[13px] text-alert-ink" role="alert">
            {t.failed}
          </p>
        )}
      </div>
    </section>
  );
}

/** In the footer, once the guide is hidden. */
export function ShowDemoGuide({ onShow }: { onShow: () => void }) {
  const t = useText(TEXT);
  return (
    <button type="button" onClick={onShow} className={TEXT_BUTTON}>
      {t.show}
    </button>
  );
}
