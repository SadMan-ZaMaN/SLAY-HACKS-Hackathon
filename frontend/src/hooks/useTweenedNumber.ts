import { useEffect, useRef, useState } from "react";

const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Glides a number to its new value instead of jumping, so a change reads as
 * "went up" or "went down" at a glance. Each animation frame moves it closer,
 * fast at first and slow at the end (ease-out). People who ask their system
 * for less motion get the new value straight away.
 */
export function useTweenedNumber(target: number, durationMs = 600): number {
  const [shown, setShown] = useState(target);
  const shownRef = useRef(target); // where the number is right now, even mid-animation

  useEffect(() => {
    const from = shownRef.current;
    if (from === target || prefersReducedMotion()) {
      shownRef.current = target;
      setShown(target);
      return;
    }
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - (1 - t) ** 3;
      shownRef.current = from + (target - from) * eased;
      setShown(shownRef.current);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame); // a newer target starts from wherever this one stopped
  }, [target, durationMs]);

  return shown;
}
