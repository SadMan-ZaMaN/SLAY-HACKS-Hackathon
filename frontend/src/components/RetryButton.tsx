import { useLang, useText } from "../lib/i18n";

const TEXT = { en: "Try again", bn: "আবার চেষ্টা করুন" };

// Both mark their language: they also sit on the English-only pages.

export function RetryButton({ onClick }: { onClick: () => void }) {
  const label = useText(TEXT);
  return (
    <button type="button" onClick={onClick} lang={useLang()} className="min-h-11 cursor-pointer bg-ink px-4 py-2 text-sm font-medium text-ground">
      {label}
    </button>
  );
}

/** The same, as quiet underlined text, for a part of a page that failed while the rest works. */
export function RetryLink({ onClick }: { onClick: () => void }) {
  const label = useText(TEXT);
  return (
    <button
      type="button"
      onClick={onClick}
      lang={useLang()}
      className="inline-flex min-h-11 cursor-pointer items-center font-medium text-ink underline decoration-hairline underline-offset-4 hover:decoration-current"
    >
      {label}
    </button>
  );
}
