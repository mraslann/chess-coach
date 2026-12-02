import { useEffect, useState } from "react";
import { RotateCcw, Search, X } from "lucide-react";
import type {
  GameFiltersState,
  PlayerColor,
  PlayerResult,
  TimeClass,
} from "../api/types";
import { countActiveFilters, isDateRangeInvalid } from "../utils/format";

interface GameFiltersProps {
  filters: GameFiltersState;
  onChange: (next: GameFiltersState) => void;
  onReset: () => void;
  disabled?: boolean;
}

const LABEL_CLASS = "block text-xs font-medium text-ink-muted mb-1";
const INPUT_BASE =
  "h-9 w-full rounded border border-hairline bg-surface px-2.5 text-sm text-ink-primary placeholder:text-ink-muted/70 disabled:opacity-60 disabled:bg-subtle/60";

export function GameFilters({
  filters,
  onChange,
  onReset,
  disabled = false,
}: GameFiltersProps) {
  const [searchInput, setSearchInput] = useState(filters.search);

  // Sync local search input when filters are reset externally
  useEffect(() => {
    setSearchInput(filters.search);
  }, [filters.search]);

  // Debounce search text propagation
  useEffect(() => {
    if (searchInput === filters.search) {
      return;
    }
    const timer = window.setTimeout(() => {
      onChange({ ...filters, search: searchInput });
    }, 280);
    return () => window.clearTimeout(timer);
  }, [searchInput, filters, onChange]);

  const dateInvalid = isDateRangeInvalid(filters.dateFrom, filters.dateTo);
  const activeCount = countActiveFilters({
    ...filters,
    search: searchInput,
  });

  const dateInputClass = `${INPUT_BASE} tabular-nums ${
    dateInvalid ? "border-outcome-lossInk" : ""
  }`;

  return (
    <section
      aria-label="Filter games"
      className="bg-surface border border-hairline rounded-md p-4"
    >
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-[minmax(200px,1.8fr)_minmax(118px,1fr)_minmax(100px,0.85fr)_minmax(100px,0.85fr)_minmax(140px,1.15fr)_minmax(140px,1.15fr)] gap-3">
        {/* Search */}
        <div className="sm:col-span-2 md:col-span-3 lg:col-span-1">
          <label htmlFor="filter-search" className={LABEL_CLASS}>
            Search
          </label>
          <div className="relative">
            <Search
              className="w-4 h-4 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
            <input
              id="filter-search"
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              disabled={disabled}
              placeholder="Opening, ECO, or opponent"
              className={`${INPUT_BASE} pl-8 pr-8`}
            />
            {searchInput && !disabled && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput("");
                  onChange({ ...filters, search: "" });
                }}
                aria-label="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 text-ink-muted hover:text-ink-primary rounded"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>

        {/* Time control */}
        <div>
          <label htmlFor="filter-time-class" className={LABEL_CLASS}>
            Time control
          </label>
          <select
            id="filter-time-class"
            value={filters.timeClass}
            onChange={(e) =>
              onChange({
                ...filters,
                timeClass: e.target.value as "" | TimeClass,
              })
            }
            disabled={disabled}
            className={INPUT_BASE}
          >
            <option value="">All</option>
            <option value="bullet">Bullet</option>
            <option value="blitz">Blitz</option>
            <option value="rapid">Rapid</option>
            <option value="daily">Daily</option>
          </select>
        </div>

        {/* Color */}
        <div>
          <label htmlFor="filter-color" className={LABEL_CLASS}>
            Color
          </label>
          <select
            id="filter-color"
            value={filters.color}
            onChange={(e) =>
              onChange({
                ...filters,
                color: e.target.value as "" | PlayerColor,
              })
            }
            disabled={disabled}
            className={INPUT_BASE}
          >
            <option value="">All</option>
            <option value="white">White</option>
            <option value="black">Black</option>
          </select>
        </div>

        {/* Result */}
        <div>
          <label htmlFor="filter-result" className={LABEL_CLASS}>
            Result
          </label>
          <select
            id="filter-result"
            value={filters.result}
            onChange={(e) =>
              onChange({
                ...filters,
                result: e.target.value as "" | PlayerResult,
              })
            }
            disabled={disabled}
            className={INPUT_BASE}
          >
            <option value="">All</option>
            <option value="win">Win</option>
            <option value="loss">Loss</option>
            <option value="draw">Draw</option>
          </select>
        </div>

        {/* Date From (UTC) */}
        <div>
          <label htmlFor="filter-date-from" className={LABEL_CLASS}>
            From (UTC)
          </label>
          <input
            id="filter-date-from"
            type="date"
            value={filters.dateFrom}
            onChange={(e) =>
              onChange({ ...filters, dateFrom: e.target.value })
            }
            disabled={disabled}
            aria-invalid={dateInvalid || undefined}
            aria-describedby={dateInvalid ? "date-range-error" : undefined}
            className={dateInputClass}
          />
        </div>

        {/* Date To (UTC) */}
        <div>
          <label htmlFor="filter-date-to" className={LABEL_CLASS}>
            To (UTC)
          </label>
          <input
            id="filter-date-to"
            type="date"
            value={filters.dateTo}
            onChange={(e) => onChange({ ...filters, dateTo: e.target.value })}
            disabled={disabled}
            aria-invalid={dateInvalid || undefined}
            aria-describedby={dateInvalid ? "date-range-error" : undefined}
            className={dateInputClass}
          />
        </div>
      </div>

      {(dateInvalid || activeCount > 0) && (
        <div className="mt-3 pt-3 border-t border-hairline flex flex-wrap items-center justify-between gap-2 text-xs">
          <div>
            {dateInvalid ? (
              <p
                id="date-range-error"
                role="alert"
                className="text-outcome-lossInk font-medium"
              >
                Start date must be on or before end date.
              </p>
            ) : (
              <p className="text-ink-muted tabular-nums">
                {activeCount === 1
                  ? "1 filter active"
                  : `${activeCount} filters active`}
              </p>
            )}
          </div>

          {activeCount > 0 && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                onReset();
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-hairline bg-surface text-ink-primary font-medium hover:bg-subtle transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Reset filters</span>
            </button>
          )}
        </div>
      )}
    </section>
  );
}
