import { createContext, useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import { localIsoDate } from "../lib/format";
import { navigate } from "../lib/route";

export type Demo =
  /** Asking the server whether this is the demo, and building today's if it is. */
  | { kind: "opening" }
  /** Not the demo. */
  | { kind: "off" }
  /** The server can't be reached, didn't answer, or failed: every page needs it, so the app says so at once. */
  | { kind: "failed"; message: string }
  /** The public demo. `round` goes up with each reset, so the pages load again. */
  | { kind: "on"; round: number; resetting: boolean; failed: boolean };

/** True on the public demo, for the few things only it offers (a sample photo on This hour). */
export const DemoOn = createContext(false);

/**
 * On the public demo, today's ready-made day is built before any page loads its data,
 * so every page opens on the same working day. Elsewhere, the answer is "off" and
 * nothing changes.
 */
export function useDemo() {
  const [demo, setDemo] = useState<Demo>({ kind: "opening" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setDemo({ kind: "opening" });
    api
      .openDemo(localIsoDate())
      .then((state) => {
        if (!cancelled) setDemo(state.enabled ? { kind: "on", round: 0, resetting: false, failed: false } : { kind: "off" });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        // No answer, too slow, or a server fault: the page's own loading would only wait (up to 45 s) and fail again.
        // Any other "no" (an older server without the demo, say): carry on as the real app.
        const unreachable = error instanceof ApiError && error.kind !== "answer";
        setDemo(unreachable ? { kind: "failed", message: error.message } : { kind: "off" });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  /** Builds the demo again and starts the story over, on the morning plan. */
  async function reset() {
    if (demo.kind !== "on" || demo.resetting) return;
    setDemo({ ...demo, resetting: true, failed: false });
    try {
      await api.resetDemo(localIsoDate());
      setDemo({ kind: "on", round: demo.round + 1, resetting: false, failed: false });
      navigate("/");
    } catch {
      setDemo({ ...demo, resetting: false, failed: true }); // the guide says so, in the language chosen
    }
  }

  return { demo, reset, retry: () => setAttempt((n) => n + 1) };
}
