import { useEffect, useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import { Calendar, Search, X } from "lucide-react";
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

const SELECT_CLASS =
  "h-7 bg-transparent hover:bg-[#1E1D19] rounded-[3px] pl-2 text-xs font-semibold text-[#B5AFA5] focus:outline-none cursor-pointer disabled:opacity-50";

export function GameFilters({
  filters,
  onChange,
  onReset,
  disabled = false,
}: GameFiltersProps) {
  const [searchInput, setSearchInput] = useState(filters.search);
  const [datesOpen, setDatesOpen] = useState(false);

  useEffect(() => {
    setSearchInput(filters.search);
  }, [filters.search]);

  useEffect(() => {
    if (searchInput === filters.search) {
      return;
    }
    const timer = window.setTimeout(() => {
      onChange({ ...filters, search: searchInput });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput, filters, onChange]);

  const dateInvalid = isDateRangeInvalid(filters.dateFrom, filters.dateTo);
  const hasDateFilter = Boolean(filters.dateFrom || filters.dateTo);
  const activeCount = countActiveFilters({
    ...filters,
    search: searchInput,
  });

  function handleClearDates() {
    onChange({ ...filters, dateFrom: "", dateTo: "" });
  }

  return (
    <div className="shrink-0 border-b border-[#2C2924] bg-[#141311]">
      <div
        role="search"
        aria-label="Filter games"
        className="min-h-[48px] px-4 py-2 sm:py-0 flex flex-wrap sm:flex-nowrap items-center gap-x-2 gap-y-2"
      >
        {/* Borderless inline search */}
        <div className="relative flex-1 min-w-[160px] flex items-center">
          <Search
            className="w-3.5 h-3.5 text-[#6B655D] shrink-0 mr-2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            id="filter-search"
            type="text"
            aria-label="Search opening, ECO, or opponent"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            disabled={disabled}
            placeholder="Search opening, ECO, or opponent…"
            className="w-full h-7 bg-transparent text-[13.5px] text-[#EAE6DF] placeholder-[#6B655D] focus:outline-none pr-6"
          />
          {searchInput && !disabled && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                onChange({ ...filters, search: "" });
              }}
              aria-label="Clear search"
              className="absolute right-0 p-1 text-[#918B81] hover:text-[#EAE6DF] rounded-[2px]"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          )}
        </div>

        <div
          className="hidden sm:block h-4 w-px bg-[#2C2924] shrink-0"
          aria-hidden="true"
        />

        {/* Compact inline controls */}
        <div className="flex flex-wrap sm:flex-nowrap items-center gap-1.5 shrink-0">
          <select
            id="filter-time-class"
            aria-label="Time control"
            value={filters.timeClass}
            onChange={(e) =>
              onChange({
                ...filters,
                timeClass: e.target.value as "" | TimeClass,
              })
            }
            disabled={disabled}
            className={SELECT_CLASS}
          >
            <option value="">All speeds</option>
            <option value="rapid">Rapid</option>
            <option value="blitz">Blitz</option>
            <option value="bullet">Bullet</option>
            <option value="daily">Daily</option>
          </select>

          <select
            id="filter-color"
            aria-label="Color"
            value={filters.color}
            onChange={(e) =>
              onChange({
                ...filters,
                color: e.target.value as "" | PlayerColor,
              })
            }
            disabled={disabled}
            className={SELECT_CLASS}
          >
            <option value="">Both sides</option>
            <option value="white">White</option>
            <option value="black">Black</option>
          </select>

          <select
            id="filter-result"
            aria-label="Result"
            value={filters.result}
            onChange={(e) =>
              onChange({
                ...filters,
                result: e.target.value as "" | PlayerResult,
              })
            }
            disabled={disabled}
            className={SELECT_CLASS}
          >
            <option value="">Any result</option>
            <option value="win">Wins</option>
            <option value="loss">Losses</option>
            <option value="draw">Draws</option>
          </select>

          {/* Dates Popover */}
          <Popover.Root open={datesOpen} onOpenChange={setDatesOpen}>
            <Popover.Trigger asChild>
              <button
                type="button"
                disabled={disabled}
                aria-label="Filter by UTC date range"
                className={`h-7 px-2 rounded-[3px] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors disabled:opacity-50 ${
                  dateInvalid
                    ? "bg-[#281919] text-[#E39A9A]"
                    : hasDateFilter
                      ? "bg-[#25231F] text-[#EAE6DF]"
                      : "bg-transparent hover:bg-[#1E1D19] text-[#B5AFA5]"
                }`}
              >
                <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Dates</span>
                {hasDateFilter && (
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      dateInvalid ? "bg-[#C86A6A]" : "bg-[#C49A5C]"
                    }`}
                    aria-hidden="true"
                  />
                )}
              </button>
            </Popover.Trigger>

            <Popover.Portal>
              <Popover.Content
                side="bottom"
                align="end"
                sideOffset={8}
                className="z-50 w-[276px] bg-[#1B1A17] border border-[#34302A] rounded-[4px] p-3.5 text-[#EAE6DF]"
              >
                <div className="flex items-center justify-between mb-2.5">
                  <span className="text-xs font-semibold text-[#EAE6DF]">
                    Date range (UTC)
                  </span>
                  {hasDateFilter && (
                    <button
                      type="button"
                      onClick={handleClearDates}
                      className="text-xs font-semibold text-[#C49A5C] hover:text-[#D0A86C]"
                    >
                      Clear
                    </button>
                  )}
                </div>

                <div className="space-y-2.5">
                  <div>
                    <label
                      htmlFor="filter-date-from"
                      className="block text-[11px] font-semibold text-[#918B81] mb-1"
                    >
                      From (UTC)
                    </label>
                    <input
                      id="filter-date-from"
                      type="date"
                      value={filters.dateFrom}
                      onChange={(e) =>
                        onChange({ ...filters, dateFrom: e.target.value })
                      }
                      aria-invalid={dateInvalid || undefined}
                      aria-describedby={
                        dateInvalid ? "date-range-error-popover" : undefined
                      }
                      className={`w-full h-8 px-2.5 bg-[#141311] border rounded-[3px] text-xs text-[#EAE6DF] tabular focus:outline-none ${
                        dateInvalid
                          ? "border-[#C86A6A]"
                          : "border-[#34302A] focus:border-[#C49A5C]"
                      }`}
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="filter-date-to"
                      className="block text-[11px] font-semibold text-[#918B81] mb-1"
                    >
                      To (UTC)
                    </label>
                    <input
                      id="filter-date-to"
                      type="date"
                      value={filters.dateTo}
                      onChange={(e) =>
                        onChange({ ...filters, dateTo: e.target.value })
                      }
                      aria-invalid={dateInvalid || undefined}
                      aria-describedby={
                        dateInvalid ? "date-range-error-popover" : undefined
                      }
                      className={`w-full h-8 px-2.5 bg-[#141311] border rounded-[3px] text-xs text-[#EAE6DF] tabular focus:outline-none ${
                        dateInvalid
                          ? "border-[#C86A6A]"
                          : "border-[#34302A] focus:border-[#C49A5C]"
                      }`}
                    />
                  </div>
                </div>

                {dateInvalid && (
                  <p
                    id="date-range-error-popover"
                    role="alert"
                    className="mt-2.5 text-xs font-semibold text-[#E39A9A]"
                  >
                    Start date must be on or before end date.
                  </p>
                )}
              </Popover.Content>
            </Popover.Portal>
          </Popover.Root>

          {activeCount > 0 && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                onReset();
              }}
              className="h-7 px-2 rounded-[3px] text-xs font-semibold text-[#C49A5C] hover:bg-[#25231F] shrink-0 transition-colors"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {/* Persistent inline validation banner if dates are invalid while popover is closed */}
      {dateInvalid && !datesOpen && (
        <div
          role="alert"
          className="px-4 py-2 border-t border-[#5A2B2B] bg-[#281919] flex items-center justify-between gap-3 text-xs text-[#E39A9A]"
        >
          <span>Start date must be on or before end date.</span>
          <button
            type="button"
            onClick={handleClearDates}
            className="font-semibold text-[#FAF7F2] hover:text-[#C49A5C] shrink-0"
          >
            Clear dates
          </button>
        </div>
      )}
    </div>
  );
}
