import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DayRecord, LineOverview, Style } from "../api/types";
import { localIsoDate } from "../lib/format";

export interface LineData {
  style: Style;
  overview: LineOverview;
  /** Today's date as YYYY-MM-DD, in the phone's time zone. */
  day: string;
  /** Today as saved, or null if the day hasn't been started. */
  today: DayRecord | null;
}

/** Loads the garment style, the line and today's saved day once, when the page opens. */
export function useLineData() {
  const [data, setData] = useState<LineData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    const day = localIsoDate();
    Promise.all([api.style(), api.line(), api.day(day)])
      .then(([style, overview, today]) => {
        if (!cancelled) setData({ style, overview, day, today });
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
