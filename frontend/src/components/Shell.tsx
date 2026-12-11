import type { ReactNode } from "react";
import { todayLabel } from "../lib/format";
import { Link } from "./Link";

/** Shared width and side padding, so the top bar, page and footer line up. */
const COLUMN = "mx-auto w-full max-w-[1160px] px-5 sm:px-8 lg:px-12";

/** short: what fits a phone's header. */
const PAGES = [
  { path: "/", label: "Morning plan", short: "Morning" },
  { path: "/hour", label: "This hour", short: "Hour" },
  { path: "/order", label: "Order", short: "Order" },
  { path: "/safeguards", label: "Safeguards", short: "Safeguards" },
];

export function Shell({ path, children }: { path: string; children: ReactNode }) {
  return (
    <div className="min-h-dvh">
      <header className="border-b border-hairline bg-ground">
        <div className={`${COLUMN} flex h-16 items-center gap-5 sm:gap-8`}>
          <Link href="/" className="flex items-baseline gap-2.5 leading-none">
            <span className="text-[21px] font-bold tracking-[-0.01em] font-stretch-[85%]">LineSathi</span>
            <span lang="bn" className="hidden text-base font-medium text-muted sm:inline">
              লাইনসাথী
            </span>
          </Link>
          <nav aria-label="Main" className="flex h-full gap-4 text-sm sm:gap-6">
            {PAGES.map((page) => {
              const current = page.path === path || (page.path === "/" && !PAGES.some((p) => p.path === path));
              return (
                <Link
                  key={page.path}
                  href={page.path}
                  aria-current={current ? "page" : undefined}
                  className={`flex items-center border-b-2 pt-0.5 ${current ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"}`}
                >
                  <span className="sm:hidden">{page.short}</span>
                  <span className="hidden sm:inline">{page.label}</span>
                </Link>
              );
            })}
          </nav>
          <p className="ml-auto hidden text-sm text-muted sm:block">
            Line A<span className="hidden sm:inline"> · Basic polo · {todayLabel()}</span>
          </p>
        </div>
      </header>

      <main className={`${COLUMN} pt-10 pb-16 lg:pt-16 lg:pb-24`}>{children}</main>

      <footer className={`${COLUMN} pb-28 lg:pb-10`}>
        <p className="border-t border-hairline pt-5 text-[13px] text-muted">
          Sample data: a real published operation bulletin for a polo shirt, with made-up workers.
        </p>
      </footer>
    </div>
  );
}
