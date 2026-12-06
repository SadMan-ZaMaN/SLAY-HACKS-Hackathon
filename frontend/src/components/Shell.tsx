import type { ReactNode } from "react";
import { todayLabel } from "../lib/format";

/** Shared width and side padding, so the top bar, page and footer line up. */
const COLUMN = "mx-auto w-full max-w-[1160px] px-5 sm:px-8 lg:px-12";

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh">
      <header className="border-b border-hairline bg-ground">
        <div className={`${COLUMN} flex h-16 items-center gap-8`}>
          <a href="/" className="flex items-baseline gap-2.5 leading-none">
            <span className="text-[21px] font-bold tracking-[-0.01em] font-stretch-[85%]">LineSathi</span>
            <span lang="bn" className="text-base font-medium text-muted">
              লাইনসাথী
            </span>
          </a>
          <nav aria-label="Main" className="text-sm">
            <a href="/" aria-current="page" className="text-ink">
              Morning plan
            </a>
          </nav>
          <p className="ml-auto text-sm text-muted">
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
