const STORAGE_KEY = "linesathi-demo-visitor";

let id: string | null = null;

/**
 * A random id for this browser, so the public demo can give each visitor their own copy and
 * two people never see or reset each other's. It says nothing about the person, and the real
 * app's server ignores it.
 */
export function visitorId(): string {
  if (id) return id;
  try {
    id = localStorage.getItem(STORAGE_KEY);
  } catch {
    // storage blocked: the id lasts until the page is closed
  }
  if (!id || !/^[0-9a-f]{32}$/.test(id)) {
    id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // as above
    }
  }
  return id;
}
