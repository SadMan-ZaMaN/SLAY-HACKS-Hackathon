import type { LineOverview, PlanRequest, PlanResponse, SheetRequest, Style } from "./types";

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
};
