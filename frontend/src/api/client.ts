import type {
  ChangePlanRequest,
  DayAnalysis,
  DayRecord,
  DemoState,
  Forecast,
  LineOverview,
  OrderCheck,
  OrderRecord,
  OrderRequest,
  OvertimeRequest,
  OvertimeYear,
  PhotoReview,
  PlanRequest,
  PlanResponse,
  SafeguardsReport,
  SaveHourRequest,
  SheetRequest,
  StartDayRequest,
  Style,
} from "./types";
import { localIsoDate } from "../lib/format";
import { currentLang, type Lang } from "../lib/i18n";
import { visitorId } from "../lib/visitor";

/**
 * What went wrong, so a screen can say something a supervisor can act on:
 * - offline: no answer at all (Wi-Fi or mobile data down, or the server off);
 * - timeout: the server didn't answer within TIMEOUT_MS;
 * - server: the server failed on its side (5xx with no explanation);
 * - answer: the server answered "no" and said why (the message is its explanation).
 */
export type ApiErrorKind = "offline" | "timeout" | "server" | "answer";

/**
 * An error the user should see, with the HTTP status (0 = no answer) and the language its message
 * is in: the client's own messages follow the language chosen, the server's explanations are English.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly lang: Lang;

  constructor(status: number, message: string, kind: ApiErrorKind = "answer", lang: Lang = currentLang()) {
    super(message);
    this.status = status;
    this.kind = kind;
    this.lang = lang;
  }
}

/** Longer than any request takes on a slow server (the slowest, a plan or a photo, takes seconds), so only a hung one is cut. */
const TIMEOUT_MS = 45_000;

/** The client's own messages, written in the language chosen when the error happens. */
const MESSAGES = {
  en: {
    offline: "Can't reach LineSathi. Check the Wi-Fi or mobile data, then try again.",
    timeout: "LineSathi is taking too long to answer. Try again in a minute.",
    server: "Something went wrong on LineSathi's side. Try again in a minute.",
    failed: (status: number) => `That didn't work (error ${status}). Try again.`,
  },
  bn: {
    offline: "LineSathi-তে পৌঁছানো যাচ্ছে না। ওয়াই-ফাই বা মোবাইল ডেটা দেখে আবার চেষ্টা করুন।",
    timeout: "LineSathi উত্তর দিতে অনেক সময় নিচ্ছে। এক মিনিট পরে আবার চেষ্টা করুন।",
    server: "LineSathi-র দিকে কোনো সমস্যা হয়েছে। এক মিনিট পরে আবার চেষ্টা করুন।",
    failed: (status: number) => `কাজটি হলো না (ত্রুটি ${status})। আবার চেষ্টা করুন।`,
  },
};

/** Sends a request and returns the response if it succeeded; otherwise throws an ApiError. */
async function send(path: string, init?: RequestInit): Promise<Response> {
  const words = MESSAGES[currentLang()];
  // Our own signal: it stops a request that hangs, and passes on the caller's "never mind".
  const controller = new AbortController();
  const caller = init?.signal;
  let timedOut = false;
  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, TIMEOUT_MS);
  const passOn = () => controller.abort();
  if (caller?.aborted) controller.abort();
  caller?.addEventListener("abort", passOn, { once: true });

  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      // The last two matter only to the public demo, which keeps a separate copy for each visitor.
      headers: { "Content-Type": "application/json", "X-Demo-Visitor": visitorId(), "X-Demo-Day": localIsoDate(), ...init?.headers },
      signal: controller.signal,
    });
  } catch {
    if (timedOut) throw new ApiError(0, words.timeout, "timeout");
    if (caller?.aborted) throw new DOMException("The request was cancelled.", "AbortError"); // the screen moved on: not an error
    throw new ApiError(0, words.offline, "offline");
  } finally {
    window.clearTimeout(timer);
    caller?.removeEventListener("abort", passOn);
  }

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? detailText(body.detail) : null;
    if (detail) throw new ApiError(response.status, detail, "answer", "en");
    // No explanation: a 5xx is the server's fault (in development, also the proxy when the backend isn't running)
    if (response.status >= 500) throw new ApiError(response.status, words.server, "server");
    throw new ApiError(response.status, words.failed(response.status));
  }
  return response;
}

/**
 * The backend's error message. Our own errors send one sentence; a request that
 * fails validation (422) sends a list, e.g. [{"msg": "Value error, The ship date must be after..."}].
 */
function detailText(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return null;
  const messages = detail
    .map((item: unknown) => (item && typeof item === "object" && "msg" in item && typeof item.msg === "string" ? item.msg : null))
    .filter((msg): msg is string => msg !== null)
    .map((msg) => msg.replace(/^Value error, /, ""));
  return messages.length > 0 ? messages.join(" ") : null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

/** For endpoints that return a file (like the PDF sheet) instead of JSON. */
async function requestFile(path: string, init?: RequestInit): Promise<Blob> {
  return (await send(path, init)).blob();
}

export const api = {
  style: () => request<Style>("/api/style"),
  line: () => request<LineOverview>("/api/line"),
  plan: (body: PlanRequest, signal?: AbortSignal) =>
    request<PlanResponse>("/api/plan", { method: "POST", body: JSON.stringify(body), signal }),
  sheet: (body: SheetRequest) => requestFile("/api/sheet", { method: "POST", body: JSON.stringify(body) }),
  /** A saved day (date as YYYY-MM-DD), or null if it hasn't been started. */
  day: (day: string) => request<DayRecord | null>(`/api/days/${day}`),
  /** The plan saved for a started day, in the same shape as plan(). */
  savedPlan: (day: string, signal?: AbortSignal) => request<PlanResponse>(`/api/days/${day}/plan`, { signal }),
  startDay: (day: string, body: StartDayRequest) =>
    request<DayRecord>(`/api/days/${day}`, { method: "PUT", body: JSON.stringify(body) }),
  /** On the demo: a photo of today's sheet after the next hour, drawn by the server. Read it like any photo. */
  demoSamplePhoto: (day: string) => requestFile(`/api/demo/sample-photo?day=${day}`),
  /** Reads a photo of today's sheet. Saves nothing: the supervisor checks the numbers first. */
  reviewPhoto: (day: string, photo: Blob) =>
    request<PhotoReview>(`/api/days/${day}/photo`, { method: "POST", body: photo, headers: { "Content-Type": photo.type || "image/jpeg" } }),
  saveHour: (day: string, hour: number, body: SaveHourRequest) =>
    request<DayRecord>(`/api/days/${day}/hours/${hour}`, { method: "PUT", body: JSON.stringify(body) }),
  analysis: (day: string, signal?: AbortSignal) => request<DayAnalysis>(`/api/days/${day}/analysis`, { signal }),
  /** Works to a new plan from an hour not yet counted. */
  changePlan: (day: string, fromHour: number, body: ChangePlanRequest) =>
    request<DayRecord>(`/api/days/${day}/plans/${fromHour}`, { method: "PUT", body: JSON.stringify(body) }),
  /** Saves the overtime worked after the regular hours, and the shirts finished in it. */
  saveOvertime: (day: string, body: OvertimeRequest) =>
    request<DayRecord>(`/api/days/${day}/overtime`, { method: "PUT", body: JSON.stringify(body) }),
  /** Overtime each worker has worked this year and this week, against the law's limits. */
  overtimeYear: (day: string, signal?: AbortSignal) => request<OvertimeYear>(`/api/overtime?${new URLSearchParams({ day })}`, { signal }),
  /** The order the line is sewing, or null if none has been set. */
  order: (signal?: AbortSignal) => request<OrderRecord | null>("/api/order", { signal }),
  /** Sets the order the line is sewing. The previous one is kept as history. */
  setOrder: (body: OrderRequest) => request<OrderRecord>("/api/order", { method: "PUT", body: JSON.stringify(body) }),
  /** The chance the order ships on time, with this many hours of overtime a day (0 to 2). */
  forecast: (day: string, overtime: number, signal?: AbortSignal) =>
    request<Forecast>(`/api/order/forecast?${new URLSearchParams({ day, overtime: String(overtime) })}`, { signal }),
  /** Could the line take a new order after the current one? Saves nothing. */
  checkOrder: (day: string, quantity: number, shipDate: string, overtime: number, signal?: AbortSignal) =>
    request<OrderCheck>(
      `/api/order/check?${new URLSearchParams({ day, quantity: String(quantity), ship_date: shipDate, overtime: String(overtime) })}`,
      { signal },
    ),
  /** Every limit the app keeps, with its state today. */
  safeguards: (day: string, signal?: AbortSignal) => request<SafeguardsReport>(`/api/safeguards?${new URLSearchParams({ day })}`, { signal }),
  /** On the public demo, builds today's demo if it isn't yet. Elsewhere it answers enabled: false and does nothing. */
  openDemo: (day: string) => request<DemoState>(`/api/demo/open?${new URLSearchParams({ day })}`, { method: "POST" }),
  /** Starts the demo over: everything saved since it was built is forgotten. */
  resetDemo: (day: string) => request<DemoState>(`/api/demo/reset?${new URLSearchParams({ day })}`, { method: "POST" }),
};
