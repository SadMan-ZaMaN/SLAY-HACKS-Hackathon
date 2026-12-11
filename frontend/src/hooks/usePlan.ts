import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { PlanResponse } from "../api/types";

export interface PlanResult {
  response: PlanResponse;
  /** The move limit this answer was made with (null = no limit). */
  maxMoves: number | null;
}

const WAIT_MS = 350;

/**
 * Asks the backend for a plan whenever the absences, the people kept in place or the move limit change.
 *
 * Two details make it feel calm instead of jumpy:
 * - it waits 350 ms after the last change, so tapping three names sends one request, not three;
 * - it cancels the previous request, so an old, slow answer can never replace a newer one.
 * The last good answer stays on screen while the new one is calculated.
 *
 * Plans for `day` use the speeds learned on the days before it. With `saved`,
 * it shows the plan saved for that day instead of solving again: the solver can
 * find several equally good seatings, and people are already sitting in the saved one.
 */
export function usePlan(absent: string[], keep: string[], maxMoves: number | null, enabled: boolean, day: string, saved = false) {
  const [result, setResult] = useState<PlanResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);
  const key = JSON.stringify([absent, keep, maxMoves, day, saved]);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    setLoading(true);

    const timer = window.setTimeout(() => {
      const request = saved ? api.savedPlan(day, controller.signal) : api.plan({ absent, keep, max_moves: maxMoves, day }, controller.signal);
      request
        .then((response) => {
          setResult({ response, maxMoves });
          setError(null);
          setLoading(false);
        })
        .catch((e: unknown) => {
          if (controller.signal.aborted) return;
          setError(e instanceof ApiError ? e : new ApiError(0, String(e)));
          setLoading(false);
        });
    }, WAIT_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
    // `key` captures every value the request depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);

  return { result, error, loading };
}
