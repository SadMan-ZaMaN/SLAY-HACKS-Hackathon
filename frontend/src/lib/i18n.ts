import { useSyncExternalStore } from "react";

/**
 * English or Bangla, English by default. The choice is kept on the phone (localStorage),
 * like the router keeps the page: any component can read it with useLang(), and
 * setLang() re-renders every one of them.
 *
 * Each component keeps its own words in both languages side by side:
 *
 *     const TEXT = { en: { save: "Save" }, bn: { save: "সেভ করুন" } } satisfies Bilingual;
 *     const t = useText(TEXT);
 *
 * useText() needs bn to have exactly en's shape, so a missing translation is a type error.
 * Numbers stay in Western digits in both: the printed sheet, the machine counters and the
 * digit reader all use them.
 */
export type Lang = "en" | "bn";

const STORAGE_KEY = "linesathi-lang";
const listeners = new Set<() => void>();

function stored(): Lang {
  try {
    return localStorage.getItem(STORAGE_KEY) === "bn" ? "bn" : "en";
  } catch {
    return "en"; // storage blocked: English
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The language chosen, outside a component (the API client writes its messages in it). */
export const currentLang = stored;

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, stored);
}

export function setLang(lang: Lang) {
  try {
    localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // storage blocked: the choice lasts until the page is closed
  }
  markDocument(lang);
  listeners.forEach((listener) => listener());
}

/** <html lang>, so screen readers and the browser's fonts and line breaking know the language. */
export function markDocument(lang: Lang = stored()) {
  document.documentElement.lang = lang;
}

/** A component's words, in both languages. */
export type Bilingual<T = unknown> = { en: T; bn: T };

/** The words for the language chosen. */
export function useText<T>(text: { en: T; bn: T }): T {
  return text[useLang()];
}

/** The locale for dates: Bangla month and day names, Western digits. */
export const dateLocale = (lang: Lang) => (lang === "bn" ? "bn-BD-u-nu-latn" : "en-GB");
