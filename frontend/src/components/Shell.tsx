import type { ReactNode } from "react";
import { todayLabel } from "../lib/format";
import { setLang, useLang, useText } from "../lib/i18n";
import { Link } from "./Link";

/** Shared width and side padding, so the top bar, page and footer line up. */
const COLUMN = "mx-auto w-full max-w-[1160px] px-5 sm:px-8 lg:px-12";

const PATHS = ["/", "/hour", "/order", "/safeguards"] as const;

/** label for wide screens, short for a phone's header. */
const TEXT = {
  en: {
    pages: [
      { label: "Morning plan", short: "Morning" },
      { label: "This hour", short: "Hour" },
      { label: "Order", short: "Order" },
      { label: "Safeguards", short: "Safeguards" },
    ],
    line: "Line A",
    style: "Basic polo",
    sample: "Sample data: a real published operation bulletin for a polo shirt, with made-up workers.",
  },
  bn: {
    pages: [
      { label: "সকালের প্ল্যান", short: "সকাল" },
      { label: "এই ঘণ্টা", short: "ঘণ্টা" },
      { label: "অর্ডার", short: "অর্ডার" },
      { label: "সুরক্ষা", short: "সুরক্ষা" },
    ],
    line: "লাইন A",
    style: "বেসিক পোলো",
    sample: "নমুনা ডেটা: একটি পোলো শার্টের প্রকাশিত আসল অপারেশন বুলেটিন; কর্মীরা কাল্পনিক।",
  },
};

export function Shell({ path, children }: { path: string; children: ReactNode }) {
  const lang = useLang();
  const t = useText(TEXT);
  return (
    <div className="min-h-dvh">
      <header className="border-b border-hairline bg-ground">
        <div className={`${COLUMN} flex h-16 items-center gap-5 sm:gap-8`}>
          <Link href="/" className="flex items-baseline gap-2.5 leading-none">
            <span className="text-[21px] font-bold tracking-[-0.01em] font-stretch-[85%]">LineSathi</span>
            <span lang="bn" className="hidden text-base font-medium text-muted lg:inline">
              লাইনসাথী
            </span>
          </Link>
          <nav aria-label={lang === "bn" ? "প্রধান" : "Main"} className="flex h-full gap-4 text-sm sm:gap-6">
            {PATHS.map((pagePath, i) => {
              const page = t.pages[i];
              const current = pagePath === path || (pagePath === "/" && !PATHS.some((p) => p === path));
              return (
                <Link
                  key={pagePath}
                  href={pagePath}
                  aria-current={current ? "page" : undefined}
                  className={`flex items-center border-b-2 pt-0.5 whitespace-nowrap ${current ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"}`}
                >
                  <span className="sm:hidden">{page?.short}</span>
                  <span className="hidden sm:inline">{page?.label}</span>
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto hidden items-center gap-6 sm:flex">
            <p className="hidden text-sm text-muted xl:block">
              {t.line} · {t.style} · {todayLabel(lang)}
            </p>
            <LanguageSwitch />
          </div>
        </div>
      </header>

      <main className={`${COLUMN} pt-10 pb-16 lg:pt-16 lg:pb-24`}>{children}</main>

      <footer className={`${COLUMN} pb-28 lg:pb-10`}>
        <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-3 border-t border-hairline pt-5">
          <p className="text-[13px] text-muted">{t.sample}</p>
          <div className="sm:hidden">
            <LanguageSwitch />
          </div>
        </div>
      </footer>
    </div>
  );
}

/** Names the other language in that language, so someone who can't read this one can still find theirs. */
function LanguageSwitch() {
  const lang = useLang();
  const other = lang === "en" ? "bn" : "en";
  return (
    <button
      type="button"
      onClick={() => setLang(other)}
      lang={other}
      aria-label={other === "bn" ? "বাংলায় দেখুন (Switch to Bangla)" : "Switch to English (ইংরেজিতে দেখুন)"}
      className="cursor-pointer border border-hairline px-3 py-1.5 text-sm leading-none hover:border-ink"
    >
      {other === "bn" ? "বাংলা" : "English"}
    </button>
  );
}
