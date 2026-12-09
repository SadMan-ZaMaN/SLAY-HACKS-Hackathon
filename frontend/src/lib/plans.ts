import type { LinePlan } from "../api/types";

/** True when two plans seat everyone the same way, with the same shares (to within rounding). */
export function samePlan(a: LinePlan, b: LinePlan): boolean {
  const workers = new Set([...Object.keys(a.allocations), ...Object.keys(b.allocations)]);
  for (const worker of workers) {
    const x = a.allocations[worker] ?? {};
    const y = b.allocations[worker] ?? {};
    for (const op of new Set([...Object.keys(x), ...Object.keys(y)])) {
      if (Math.abs((x[op] ?? 0) - (y[op] ?? 0)) > 1e-6) return false;
    }
  }
  return true;
}
