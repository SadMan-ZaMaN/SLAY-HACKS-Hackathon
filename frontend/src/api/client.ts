import type {
  ChangePlanRequest,
  DayAnalysis,
  DayRecord,
  LineOverview,
  PhotoReview,
  PlanRequest,
  PlanResponse,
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
    const detail =
      body && typeof body === "object" && "detail" in body && typeof body.detail === "string" ? body.detail : null;
    // Without a detail message, a 5xx from the dev proxy means the backend isn't running.
    throw new ApiError(response.status, detail ?? (response.status >= 500 ? NO_CONNECTION : `Request failed (${response.status})`));
  }
  return response;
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
  /** Reads a photo of today's sheet. Saves nothing: the supervisor checks the numbers first. */
  reviewPhoto: (day: string, photo: Blob) =>
    request<PhotoReview>(`/api/days/${day}/photo`, { method: "POST", body: photo, headers: { "Content-Type": photo.type || "image/jpeg" } }),
  saveHour: (day: string, hour: number, body: SaveHourRequest) =>
    request<DayRecord>(`/api/days/${day}/hours/${hour}`, { method: "PUT", body: JSON.stringify(body) }),
  analysis: (day: string, signal?: AbortSignal) => request<DayAnalysis>(`/api/days/${day}/analysis`, { signal }),
  /** Works to a new plan from an hour not yet counted. */
  changePlan: (day: string, fromHour: number, body: ChangePlanRequest) =>
    request<DayRecord>(`/api/days/${day}/plans/${fromHour}`, { method: "PUT", body: JSON.stringify(body) }),
};
