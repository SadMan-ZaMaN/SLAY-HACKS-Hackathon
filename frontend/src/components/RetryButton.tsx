export function RetryButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="cursor-pointer bg-ink px-4 py-2 text-sm font-medium text-ground">
      Try again
    </button>
  );
}
