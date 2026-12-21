import * as Popover from "@radix-ui/react-popover";
import type {
  GameFiltersState,
  GamePlatform,
  PlayerColor,
  PlayerResult,
  TimeClass,
} from "../api/types";
import { countNonSearchFilters, isDateRangeInvalid } from "../utils/format";

interface FilterPopoverProps {
  filters: GameFiltersState;
  hasActiveDrilldown?: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChange: (next: GameFiltersState) => void;
  onReset: () => void;
  disabled?: boolean;
}

const SELECT_CLASS =
  "w-full h-7 bg-[#141311] border border-[#2C2924] rounded-[4px] px-2 text-xs text-[#EFECE6] focus:outline-none focus:border-[#C89B54] cursor-pointer";

export function FilterPopover({
  filters,
  hasActiveDrilldown = false,
  open,
  onOpenChange,
  onChange,
  onReset,
  disabled = false,
}: FilterPopoverProps) {
  const nonSearchCount = countNonSearchFilters(filters);
  const dateInvalid = isDateRangeInvalid(filters.dateFrom, filters.dateTo);
  const hasAnyFilter =
    nonSearchCount > 0 ||
    filters.search.trim().length > 0 ||
    hasActiveDrilldown;

  return (
    <Popover.Root open={open} onOpenChange={onOpenChange}>
      <Popover.Trigger asChild>
        <button
          type="button"
          disabled={disabled}
          aria-label="Filter games"
          className={`h-7 px-2 rounded-[4px] text-xs font-semibold transition-colors flex items-center gap-1.5 shrink-0 disabled:opacity-50 ${
            dateInvalid
              ? "bg-[#281919] text-[#E39A9A]"
              : open || nonSearchCount > 0
                ? "bg-[#22201C] text-[#EFECE6]"
                : "text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#22201C]"
          }`}
        >
          <span>Filter</span>
          {nonSearchCount > 0 && (
            <span
              className={`px-1.5 py-0.2 rounded-full text-[11px] font-bold tabular leading-tight ${
                dateInvalid
                  ? "bg-[#CA6C6C] text-[#121110]"
                  : "bg-[#C89B54] text-[#121110]"
              }`}
            >
              {nonSearchCount}
            </span>
          )}
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="end"
          sideOffset={8}
          className="z-50 w-[288px] max-w-[calc(100vw-1.5rem)] bg-[#1B1A17] border border-[#332F29] rounded-[6px] p-3.5 shadow-2xl space-y-3 text-[#EFECE6]"
        >
          <div className="grid grid-cols-3 gap-2">
            <div>
              <label
                htmlFor="filter-time-class"
                className="block text-[11px] font-semibold text-[#8E887E] mb-1"
              >
                Speed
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
                className={SELECT_CLASS}
              >
                <option value="">All</option>
                <option value="rapid">Rapid</option>
                <option value="blitz">Blitz</option>
                <option value="bullet">Bullet</option>
                <option value="daily">Daily</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="filter-color"
                className="block text-[11px] font-semibold text-[#8E887E] mb-1"
              >
                Side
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
                className={SELECT_CLASS}
              >
                <option value="">Both</option>
                <option value="white">White</option>
                <option value="black">Black</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="filter-result"
                className="block text-[11px] font-semibold text-[#8E887E] mb-1"
              >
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
                className={SELECT_CLASS}
              >
                <option value="">Any</option>
                <option value="win">Win</option>
                <option value="loss">Loss</option>
                <option value="draw">Draw</option>
              </select>
            </div>
          </div>

          <div className="space-y-2">
            <div>
              <label
                htmlFor="filter-platform"
                className="block text-[11px] font-semibold text-[#8E887E] mb-1"
              >
                Source
              </label>
              <select
                id="filter-platform"
                value={filters.platform ?? ""}
                onChange={(e) =>
                  onChange({
                    ...filters,
                    platform: e.target.value as "" | GamePlatform,
                  })
                }
                className={SELECT_CLASS}
              >
                <option value="">All sources</option>
                <option value="chesscom">Chess.com</option>
                <option value="lichess">Lichess</option>
                <option value="pgn">Uploaded PGN</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label
                  htmlFor="filter-date-from"
                  className="block text-[11px] font-semibold text-[#8E887E] mb-1"
                >
                  From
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
                    dateInvalid ? "filter-date-range-error" : undefined
                  }
                  className={`w-full h-7 px-2 bg-[#141311] border rounded-[4px] text-xs text-[#EFECE6] tabular focus:outline-none ${
                    dateInvalid
                      ? "border-[#CA6C6C]"
                      : "border-[#2C2924] focus:border-[#C89B54]"
                  }`}
                />
              </div>

              <div>
                <label
                  htmlFor="filter-date-to"
                  className="block text-[11px] font-semibold text-[#8E887E] mb-1"
                >
                  To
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
                    dateInvalid ? "filter-date-range-error" : undefined
                  }
                  className={`w-full h-7 px-2 bg-[#141311] border rounded-[4px] text-xs text-[#EFECE6] tabular focus:outline-none ${
                    dateInvalid
                      ? "border-[#CA6C6C]"
                      : "border-[#2C2924] focus:border-[#C89B54]"
                  }`}
                />
              </div>
            </div>

            {dateInvalid && (
              <p
                id="filter-date-range-error"
                role="alert"
                className="text-xs font-semibold text-[#E39A9A]"
              >
                Start date must be on or before end date.
              </p>
            )}
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-[#272420]">
            <button
              type="button"
              disabled={!hasAnyFilter}
              onClick={() => {
                onReset();
                onOpenChange(false);
              }}
              className="text-xs font-semibold text-[#C89B54] hover:underline disabled:opacity-45 disabled:no-underline disabled:cursor-not-allowed"
            >
              Reset filters
            </button>
            <button
              type="button"
              onClick={() => onOpenChange(false)}
              className="h-7 px-2.5 rounded-[4px] bg-[#25231F] hover:bg-[#2F2C27] text-xs font-semibold text-[#EFECE6] transition-colors"
            >
              Done
            </button>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
