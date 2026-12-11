import { Check } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { DayAnalysis, DayRecord, HourRecord, HourReview, Suggestion } from "../api/types";
import { AnalysisPanel } from "../components/AnalysisPanel";
import { HourReviewForm, type HourDraft } from "../components/HourReviewForm";
import { HourStrip } from "../components/HourStrip";
import { Link } from "../components/Link";
import { Notice } from "../components/Notice";
import { OvertimeToday } from "../components/OvertimeToday";
import { RetryButton } from "../components/RetryButton";
import { useLineData, type LineData } from "../hooks/useLineData";
import { joinNames } from "../lib/format";
import { useLang, useText } from "../lib/i18n";
import { shrinkPhoto } from "../lib/photo";

const EN = {
  cantLoad: "Can't load the line",
  loading: "Loading",
  stepName: (id: number) => `Step ${id}`,
  hourName: (n: number) => `Hour ${n}`,
  nothingNew: "Nothing new on this sheet",
  noNumbers: "No numbers found",
  alreadySaved: (labels: string[]) =>
    `${joinNames(labels)} ${labels.length === 1 ? "is" : "are"} already saved. Write the next hour's numbers on the sheet, then take a new photo.`,
  emptyBoxes: "The sheet was found, but its boxes look empty. Check it's today's filled-in sheet.",
  cantRead: "Couldn't read the sheet",
  tryAgain: "Try again.",
  changeMade: (from: string, name: string, jobs: string) => `From ${from}, ${name} works on ${jobs}. Tell ${name} now.`,
  saved: (labels: string[]) => `${joinNames(labels)} saved.`,
  allSaved: (hours: number) => `All ${hours} hours are saved for today. If the line works overtime, save it below.`,
  firstHour: (next: string) =>
    `When ${next} ends, photograph the sheet. Every step's number is read, and you check them before anything is saved.`,
  someSaved: (labels: string[], next: string) =>
    `${joinNames(labels)} ${labels.length === 1 ? "is" : "are"} saved. When ${next} ends, photograph the sheet again.`,
  pageTitle: "This hour on Line A",
  thisHour: "This hour",
  today: "Today",
  done: "Done",
  typeIn: "Type the numbers in",
  reading: "Reading the sheet…",
  photograph: "Photograph the sheet",
  notStarted: "Today hasn't started yet",
  notStartedBody: "Choose today's plan on the morning screen and press Start the day. Then come back here at the end of each hour.",
  goMorning: "Go to the morning plan",
};

const BN: typeof EN = {
  cantLoad: "লাইনের তথ্য আনা যাচ্ছে না",
  loading: "লোড হচ্ছে",
  stepName: (id: number) => `ধাপ ${id}`,
  hourName: (n: number) => `ঘণ্টা ${n}`,
  nothingNew: "এই শিটে নতুন কিছু নেই",
  noNumbers: "কোনো সংখ্যা পাওয়া যায়নি",
  alreadySaved: (labels: string[]) =>
    `${joinNames(labels, "bn")} আগেই সেভ করা আছে। শিটে পরের ঘণ্টার সংখ্যা লিখে নতুন করে ছবি তুলুন।`,
  emptyBoxes: "শিট পাওয়া গেছে, কিন্তু ঘরগুলো খালি মনে হচ্ছে। দেখে নিন এটি আজকের পূরণ করা শিট কিনা।",
  cantRead: "শিট পড়া গেল না",
  tryAgain: "আবার চেষ্টা করুন।",
  changeMade: (from: string, name: string, jobs: string) => `${from} থেকে ${name} কাজ করবেন: ${jobs}। এখনই ${name}-কে জানিয়ে দিন।`,
  saved: (labels: string[]) => `${joinNames(labels, "bn")} সেভ হয়েছে।`,
  allSaved: (hours: number) => `আজকের ${hours}টি ঘণ্টাই সেভ হয়েছে। লাইন ওভারটাইম করলে নিচে সেভ করুন।`,
  firstHour: (next: string) =>
    `${next} শেষ হলে শিটের ছবি তুলুন। প্রতিটি ধাপের সংখ্যা পড়া হবে, আর কিছু সেভ হওয়ার আগে আপনি সেগুলো মিলিয়ে নেবেন।`,
  someSaved: (labels: string[], next: string) => `${joinNames(labels, "bn")} সেভ হয়েছে। ${next} শেষ হলে আবার শিটের ছবি তুলুন।`,
  pageTitle: "লাইন A-এর এই ঘণ্টা",
  thisHour: "এই ঘণ্টা",
  today: "আজ",
  done: "শেষ",
  typeIn: "সংখ্যা হাতে লিখুন",
  reading: "শিট পড়া হচ্ছে…",
  photograph: "শিটের ছবি তুলুন",
  notStarted: "আজকের দিন এখনো শুরু হয়নি",
  notStartedBody: "সকালের স্ক্রিনে আজকের প্ল্যান বেছে নিয়ে “এই প্ল্যান দিয়ে দিন শুরু করুন” চাপুন। তারপর প্রতি ঘণ্টার শেষে এখানে ফিরে আসুন।",
  goMorning: "সকালের প্ল্যানে যান",
};

const TEXT = { en: EN, bn: BN };

export function ThisHour() {
  const { data, error, retry } = useLineData();
  const t = useText(TEXT);

  if (error) {
    return (
      <Notice title={t.cantLoad} action={<RetryButton onClick={retry} />}>
        {error}
      </Notice>
    );
  }
  if (!data) return <div className="h-40 w-72 max-w-full animate-pulse bg-wash" aria-label={t.loading} />;
  if (!data.today) return <NotStarted />;
  return <ThisHourReady data={data} startedDay={data.today} />;
}

type Mode =
  | { kind: "overview" }
  | { kind: "reading" }
  | { kind: "review"; queue: HourDraft[]; index: number };

type Message = { kind: "saved"; text: string } | { kind: "problem"; title: string; text: string };

function ThisHourReady({ data, startedDay }: { data: LineData; startedDay: DayRecord }) {
  const { style, overview, day } = data;
  const labels = overview.hour_labels;
  const lang = useLang();
  const t = TEXT[lang];
  const [today, setToday] = useState(startedDay);
  const [mode, setMode] = useState<Mode>({ kind: "overview" });
  const [message, setMessage] = useState<Message | null>(null);
  const savedInThisRound = useRef<string[]>([]);
  const [analysis, setAnalysis] = useState<DayAnalysis | null>(null);

  // A fresh analysis whenever the day changes: an hour saved, or the plan changed.
  useEffect(() => {
    if (today.hours.length === 0) {
      setAnalysis(null);
      return;
    }
    const controller = new AbortController();
    api
      .analysis(day, controller.signal)
      .then(setAnalysis)
      .catch(() => {}); // the hours are saved either way; the analysis just doesn't show
    return () => controller.abort();
  }, [day, today]);

  const saved = new Set(today.hours.map((h) => h.hour));
  const next = labels.findIndex((_, hour) => !saved.has(hour));
  const workerName = (id: string) => overview.line.workers.find((w) => w.id === id)?.name ?? id;
  const opName = (id: number) => style.operations.find((op) => op.id === id)?.name ?? t.stepName(id);
  const unusual = new Set(today.hours.filter((h) => h.unusual).map((h) => h.hour));
  const finished = new Map((analysis?.hours ?? []).map((h) => [h.hour, h.finished] as const));
  const labelOf = (hour: number) => labels[hour] ?? t.hourName(hour + 1);
  const planFor = (hour: number) => (today.plans.filter((p) => p.from_hour <= hour).at(-1) ?? today.plans[0])?.plan ?? { allocations: {} };

  async function readPhoto(file: File) {
    setMode({ kind: "reading" });
    setMessage(null);
    try {
      const review = await api.reviewPhoto(day, await shrinkPhoto(file));
      if (review.hours.length === 0) {
        const done = review.already_saved.map(labelOf);
        setMessage({
          kind: "problem",
          title: done.length > 0 ? t.nothingNew : t.noNumbers,
          text: done.length > 0 ? t.alreadySaved(done) : t.emptyBoxes,
        });
        setMode({ kind: "overview" });
        return;
      }
      savedInThisRound.current = [];
      setMode({ kind: "review", queue: review.hours.map(fromReview), index: 0 });
    } catch (error) {
      setMessage({ kind: "problem", title: t.cantRead, text: error instanceof ApiError ? error.message : t.tryAgain });
      setMode({ kind: "overview" });
    }
  }

  async function acceptChange(suggestion: Suggestion) {
    setToday(await api.changePlan(day, suggestion.from_hour, { plan: suggestion.plan }));
    const move = suggestion.move;
    const jobs = Object.entries(move.after)
      .map(([id, share]) => `${opName(Number(id))} ${Math.round(share * 100)}%`)
      .join(", ");
    setMessage({ kind: "saved", text: t.changeMade(labelOf(suggestion.from_hour), move.worker_name, jobs) });
    window.scrollTo(0, 0);
  }

  function typeHour(hour: number) {
    setMessage(null);
    savedInThisRound.current = [];
    setMode({ kind: "review", queue: [typedDraft(hour, labelOf(hour), style.operations.map((op) => op.id), today.hours.find((h) => h.hour === hour))], index: 0 });
  }

  async function save(draft: HourDraft) {
    const counts = draft.rows
      .filter((r) => r.value.trim() !== "")
      .map((r) => ({ operation_id: r.operationId, pieces: Number(r.value.trim()), read_as: r.readAs }));
    setToday(await api.saveHour(day, draft.hour, { source: draft.source, counts, unusual: draft.unusual }));
    savedInThisRound.current.push(draft.label);
    window.scrollTo(0, 0);
    if (mode.kind === "review" && mode.index + 1 < mode.queue.length) {
      setMode({ ...mode, index: mode.index + 1 });
    } else {
      setMode({ kind: "overview" });
      setMessage({ kind: "saved", text: t.saved(savedInThisRound.current) });
    }
  }

  const draft = mode.kind === "review" ? mode.queue[mode.index] : undefined;
  if (mode.kind === "review" && draft) {
    return (
      <HourReviewForm
        key={draft.hour}
        draft={draft}
        position={mode.queue.length > 1 ? { index: mode.index + 1, of: mode.queue.length } : null}
        style={style}
        plan={planFor(draft.hour)}
        workerName={workerName}
        onSave={save}
        onCancel={() => {
          setMode({ kind: "overview" });
          if (savedInThisRound.current.length > 0) setMessage({ kind: "saved", text: t.saved(savedInThisRound.current) });
        }}
      />
    );
  }

  const savedLabels = labels.filter((_, hour) => saved.has(hour));
  let summary: string;
  if (next === -1) summary = t.allSaved(labels.length);
  else if (savedLabels.length === 0) summary = t.firstHour(labelOf(next));
  else summary = t.someSaved(savedLabels, labelOf(next));

  return (
    <div>
      <h1 className="sr-only">{t.pageTitle}</h1>
      <section aria-label={t.thisHour}>
        <p className="label-mono text-muted">{next === -1 ? t.today : t.thisHour}</p>
        {/* Tight spacing suits the digits; a Bangla word keeps its own, or its joined letters come apart */}
        <p
          className={`mt-4 font-mono text-[clamp(4.5rem,11vw,7.5rem)] leading-[0.85] font-medium ${
            next === -1 && lang === "bn" ? "" : "tracking-[-0.07em]"
          }`}
        >
          {next === -1 ? t.done : labelOf(next)}
        </p>
        <p className="mt-7 max-w-[52ch] text-lg text-muted">{summary}</p>

        <div className="mt-8 flex max-w-xl flex-col gap-3 sm:flex-row">
          <PhotoButton reading={mode.kind === "reading"} onPick={readPhoto} />
          <button
            type="button"
            onClick={() => typeHour(next === -1 ? labels.length - 1 : next)}
            disabled={mode.kind === "reading"}
            className="flex-1 cursor-pointer border border-ink px-4 py-3 text-[15px] font-medium hover:bg-wash disabled:cursor-default disabled:opacity-50"
          >
            {t.typeIn}
          </button>
        </div>

        <div className="mt-6 max-w-xl" aria-live="polite">
          {message?.kind === "saved" && (
            <p className="flex items-center gap-2 text-[15px]">
              <Check weight="bold" className="size-4" aria-hidden="true" />
              {message.text}
            </p>
          )}
          {message?.kind === "problem" && <Notice title={message.title}>{message.text}</Notice>}
        </div>
      </section>

      {analysis && analysis.hours.length > 0 && (
        <div className="mt-16 lg:mt-24">
          <AnalysisPanel analysis={analysis} labels={labels} opName={opName} workerName={workerName} onAccept={acceptChange} />
        </div>
      )}

      <div className="mt-16 lg:mt-24">
        <HourStrip labels={labels} saved={saved} unusual={unusual} next={next} finished={finished} onPick={typeHour} />
      </div>

      <div className="mt-16 lg:mt-24">
        <OvertimeToday day={day} today={today} onSaved={setToday} />
      </div>
    </div>
  );
}

/** Opens the camera (or the file picker on a laptop) and hands back the photo. */
function PhotoButton({ reading, onPick }: { reading: boolean; onPick: (file: File) => void }) {
  const t = useText(TEXT);
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button
        type="button"
        onClick={() => input.current?.click()}
        disabled={reading}
        className="flex-1 cursor-pointer bg-ink px-4 py-3 text-[15px] font-medium text-ground transition-opacity hover:opacity-90 disabled:cursor-default disabled:opacity-60"
      >
        {reading ? t.reading : t.photograph}
      </button>
      <input
        ref={input}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ""; // so choosing the same photo again still counts as a change
          if (file) onPick(file);
        }}
      />
    </>
  );
}

function NotStarted() {
  const t = useText(TEXT);
  return (
    <div className="max-w-2xl">
      <p className="label-mono text-muted">{t.thisHour}</p>
      <h1 className="mt-4 text-[clamp(2rem,5vw,2.75rem)] leading-tight font-semibold font-stretch-[85%]">{t.notStarted}</h1>
      <p className="mt-4 text-lg text-muted">{t.notStartedBody}</p>
      <Link href="/" className="mt-8 inline-block bg-ink px-5 py-3 text-[15px] font-medium text-ground hover:opacity-90">
        {t.goMorning}
      </Link>
    </div>
  );
}

function fromReview(hour: HourReview): HourDraft {
  return {
    hour: hour.hour,
    label: hour.label,
    source: "photo",
    unusual: false,
    rows: hour.cells.map((cell) => ({
      operationId: cell.operation_id,
      value: cell.value === null ? "" : String(cell.value),
      readAs: cell.value,
      reasons: cell.reasons,
      capacity: cell.capacity,
      picture: cell.picture,
    })),
  };
}

/** An hour to type in by hand, or a saved hour to correct (keeping what the reader read). */
function typedDraft(hour: number, label: string, operationIds: number[], existing: HourRecord | undefined): HourDraft {
  return {
    hour,
    label,
    source: existing?.source ?? "typed",
    unusual: existing?.unusual ?? false,
    rows: operationIds.map((id) => {
      const count = existing?.counts.find((c) => c.operation_id === id);
      return {
        operationId: id,
        value: count ? String(count.pieces) : "",
        readAs: count?.read_as ?? null,
        reasons: [],
        capacity: null,
        picture: null,
      };
    }),
  };
}
