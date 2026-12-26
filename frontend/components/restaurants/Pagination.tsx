import type { PaginationMeta } from "@/lib/api/types";
import { Button } from "@/components/ui/Button";

export function Pagination({
  pagination,
  onPageChange,
  disabled = false,
}: {
  pagination: PaginationMeta;
  onPageChange: (nextPage: number) => void;
  disabled?: boolean;
}) {
  if (pagination.total === 0 || pagination.total_pages <= 1) {
    return null;
  }

  const startItem = (pagination.page - 1) * pagination.page_size + 1;
  const endItem = Math.min(pagination.page * pagination.page_size, pagination.total);

  return (
    <nav
      aria-label="Restaurant results pagination"
      className="flex flex-col sm:flex-row items-center justify-between gap-4 border-t border-border/80 pt-6"
    >
      <p className="text-sm text-charcoal-muted">
        Showing <span className="font-medium text-charcoal">{startItem}</span>–
        <span className="font-medium text-charcoal">{endItem}</span> of{" "}
        <span className="font-medium text-charcoal">{pagination.total}</span> restaurants
      </p>

      <div className="flex flex-wrap items-center justify-center gap-2">
        <Button
          variant="secondary"
          size="sm"
          disabled={disabled || !pagination.has_prev}
          onClick={() => onPageChange(pagination.page - 1)}
        >
          ← Previous
        </Button>
        <span className="px-2 sm:px-3 text-xs sm:text-sm font-medium text-charcoal tabular-nums whitespace-nowrap">
          Page {pagination.page} of {pagination.total_pages}
        </span>
        <Button
          variant="secondary"
          size="sm"
          disabled={disabled || !pagination.has_next}
          onClick={() => onPageChange(pagination.page + 1)}
        >
          Next →
        </Button>
      </div>
    </nav>
  );
}
