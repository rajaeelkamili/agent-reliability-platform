import { ChevronLeft, ChevronRight } from "lucide-react";

import { cn } from "./ui";

function rangeLabel(page: number, pageSize: number, total: number): string {
  if (total === 0) return "0 of 0";
  const start = page * pageSize + 1;
  const end = Math.min(total, (page + 1) * pageSize);
  return `${start}–${end} of ${total}`;
}

/**
 * Page controls for a paginated table or list.
 *
 * The caller owns the page index and the data; this component only renders
 * navigation and a precise range so users always know how much they are seeing.
 */
export function Pagination({
  page,
  pageSize,
  total,
  onPage,
  className,
  label = "rows",
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
  className?: string;
  label?: string;
}) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(page, pageCount - 1);
  const canPrev = current > 0;
  const canNext = current < pageCount - 1;

  return (
    <div
      className={cn(
        "flex flex-col gap-2 border-t border-line px-5 py-3 text-[11px] text-ink-400 sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <p className="tabular">
        {rangeLabel(current, pageSize, total)} {label}
      </p>
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => onPage(Math.max(0, current - 1))}
          disabled={!canPrev}
          aria-label="Previous page"
          className="grid h-7 w-7 place-items-center rounded-lg text-ink-400 transition-colors hover:bg-ink-100 hover:text-ink-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronLeft size={15} />
        </button>
        <span className="tabular px-2 text-[11px] font-medium text-ink-500">
          {current + 1} / {pageCount}
        </span>
        <button
          type="button"
          onClick={() => onPage(Math.min(pageCount - 1, current + 1))}
          disabled={!canNext}
          aria-label="Next page"
          className="grid h-7 w-7 place-items-center rounded-lg text-ink-400 transition-colors hover:bg-ink-100 hover:text-ink-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronRight size={15} />
        </button>
      </div>
    </div>
  );
}
