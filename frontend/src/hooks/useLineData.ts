import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { LineOverview, Style } from "../api/types";

export interface LineData {
  style: Style;
  overview: LineOverview;
}

/** Loads the garment style and the line once, when the page opens. */
export function useLineData() {
  const [data, setData] = useState<LineData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    Promise.all([api.style(), api.line()])
      .then(([style, overview]) => {
        if (!cancelled) setData({ style, overview });
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  return { data, error, retry: () => setAttempt((n) => n + 1) };
}
