import { createContext, useEffect, useState } from "react";
import { api } from "../api/client";
import { localIsoDate } from "../lib/format";
import { navigate } from "../lib/route";

export type Demo =
  /** Asking the server whether this is the demo, and building today's if it is. */
  | { kind: "opening" }
  /** Not the demo (or the server can't be reached: the page will say so). */
  | { kind: "off" }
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

  useEffect(() => {
    let cancelled = false;
    api
      .openDemo(localIsoDate())
      .then((state) => {
        if (!cancelled) setDemo(state.enabled ? { kind: "on", round: 0, resetting: false, failed: false } : { kind: "off" });
      })
      .catch(() => {
        if (!cancelled) setDemo({ kind: "off" }); // the page's own loading says what's wrong
      });
    return () => {
      cancelled = true;
    };
  }, []);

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

  return { demo, reset };
}
