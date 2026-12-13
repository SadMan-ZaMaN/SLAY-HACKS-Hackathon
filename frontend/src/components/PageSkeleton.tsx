import { useEffect, useState } from "react";
import { useLang, useText } from "../lib/i18n";

/** After this long, the skeleton says it's still loading, so slow Wi-Fi doesn't look like a broken app. */
const SLOW_MS = 8000;

const TEXT = {
  en: { loading: "Loading…", slow: "Still loading. On a slow connection this can take a little while." },
  bn: { loading: "লোড হচ্ছে…", slow: "এখনো লোড হচ্ছে। ধীর সংযোগে একটু সময় লাগতে পারে।" },
};

/**
 * What every screen shows while its data loads: the rough shape of a page, quietly pulsing
 * (still, for people who turn motion off). Screen readers hear "Loading". If nothing comes
 * back at all, the request gives up after 45 s and the screen says so (api/client.ts).
 */
export function PageSkeleton({ label }: { label?: string }) {
  const t = useText(TEXT);
  const lang = useLang(); // its own words mark their language: it also shows on the English-only pages
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), SLOW_MS);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <div role="status">
      <span className="sr-only" lang={label ? undefined : lang}>
        {label ?? t.loading}
      </span>
      <div className="animate-pulse motion-reduce:animate-none" aria-hidden="true">
        <div className="h-4 w-40 bg-wash" />
        <div className="mt-5 h-36 w-72 max-w-full bg-wash" />
      </div>
      {slow && (
        <p className="mt-6 max-w-[52ch] text-[15px] text-muted" lang={lang}>
          {t.slow}
        </p>
      )}
      <div className="animate-pulse motion-reduce:animate-none" aria-hidden="true">
        <div className="mt-8 h-4 w-96 max-w-full bg-wash" />
        <div className="mt-16 h-28 border-t border-hairline bg-wash/60" />
      </div>
    </div>
  );
}
