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

/** An error the user should see, with the HTTP status (0 = no connection). */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const NO_CONNECTION = "Can't reach the planner. Start the backend and try again.";

/** Sends a request and returns the response if it succeeded; otherwise throws an ApiError. */
async function send(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, NO_CONNECTION);
  }

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? detailText(body.detail) : null;
    // Without a detail message, a 5xx from the dev proxy means the backend isn't running.
    throw new ApiError(response.status, detail ?? (response.status >= 500 ? NO_CONNECTION : `Request failed (${response.status})`));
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
