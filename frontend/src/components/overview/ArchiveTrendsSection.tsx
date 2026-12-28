import type {
  GameDrilldownDescriptor,
  TerminationCategoryItem,
  TerminationProfile,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatSignedDelta,
} from "../../utils/format";

interface ArchiveTrendsSectionProps {
  terminations: TerminationProfile;
  embedded?: boolean;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}

const DIRECTIONAL_LOSS_CATEGORIES = new Set(["timeout", "abandonment"]);

function TerminationBarGroup({
  title,
  totalOverall,
  items,
  variant,
  withTopDivider = false,
  onDrilldown,
}: {
  title: string;
  totalOverall: number;
  items: TerminationCategoryItem[];
  variant: "loss" | "win" | "draw";
  withTopDivider?: boolean;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
}) {
  const nonZero = items.filter((item) => item.count_overall > 0);

  return (
    <div className={withTopDivider ? "pt-5 border-t border-[#201E1A]" : ""}>
      <div className="flex items-baseline justify-between text-[13px] mb-2.5">
        <span className="font-medium text-[#D5D0C7]">{title}</span>
        <span className="text-[12px] text-[#78726A] tabular">
          {formatNumber(totalOverall)}{" "}
          {totalOverall === 1 ? "game" : "games"}
        </span>
      </div>

      {nonZero.length === 0 ? (
        <p className="text-[12.5px] text-[#736D65]">None in this filter.</p>
      ) : (
        <div className="space-y-2.5">
          {nonZero.map((item) => {
            const isDirectionalLoss =
              variant === "loss" &&
              DIRECTIONAL_LOSS_CATEGORIES.has(item.category);
            const hasVerifiedDelta =
              isDirectionalLoss &&
              item.share.status === "ok" &&
              item.share.delta !== null;

            const deltaColor =
              !hasVerifiedDelta
                ? "text-[#78726A]"
                : (item.share.delta ?? 0) > 0
                  ? "text-[#CA6C6C]"
                  : (item.share.delta ?? 0) < 0
                    ? "text-[#68A27E]"
                    : "text-[#9A948A]";

            const barFillClass =
              variant === "win"
                ? "bg-[#68A27E]/75 group-hover:bg-[#68A27E]"
                : isDirectionalLoss
                  ? "bg-[#CA6C6C]/80 group-hover:bg-[#CA6C6C]"
                  : variant === "draw"
                    ? "bg-[#8E887E]/55 group-hover:bg-[#A6A096]"
                    : "bg-[#8E887E]/65 group-hover:bg-[#A6A096]";

            const sharePct = Math.max(
              0,
              Math.min(100, item.share.overall ?? 0)
            );

            return (
              <button
                key={item.category}
                type="button"
                onClick={() => onDrilldown(item.drilldown)}
                className="w-full text-left group"
              >
                <div className="flex items-baseline justify-between gap-2 text-[13px] mb-1">
                  <span className="text-[#C7C1B8] group-hover:text-[#EFECE6] transition-colors truncate">
                    {item.label}
                    {hasVerifiedDelta && (
                      <span className="text-[#736D65] text-[12px] ml-1.5 tabular">
                        {formatNumber(item.count_overall)}
                      </span>
                    )}
                  </span>
                  <span className="tabular text-[#EFECE6] shrink-0">
                    {formatPct(item.share.overall)}
                    {hasVerifiedDelta ? (
                      <span className={`text-[12px] ml-1.5 ${deltaColor}`}>
                        {formatSignedDelta(item.share.delta, "%")}
                      </span>
                    ) : (
                      <span className="text-[#78726A] text-[12px] ml-1.5">
                        {formatNumber(item.count_overall)}
                      </span>
                    )}
                  </span>
                </div>
                <div className="h-[4px] bg-[#1E1C19] rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-colors ${barFillClass}`}
                    style={{ width: `${sharePct}%` }}
                  />
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function ArchiveTrendsSection({
  terminations,
  embedded = false,
  onDrilldown,
}: ArchiveTrendsSectionProps) {
  return (
    <section
      aria-labelledby={embedded ? undefined : "overview-terminations-heading"}
      className={embedded ? "min-w-0 pt-1" : "pt-8 min-w-0"}
    >
      {!embedded && (
        <div className="flex items-baseline justify-between gap-2 mb-5">
          <h2
            id="overview-terminations-heading"
            className="text-[15px] font-semibold text-[#EFECE6]"
          >
            How games end
          </h2>
          <span className="text-[12px] text-[#78726A] tabular">
            {formatPct(terminations.draw_rate.overall)} drawn overall
          </span>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
        <div>
          <TerminationBarGroup
            title="Losses"
            totalOverall={terminations.losses_total.overall}
            items={terminations.loss_categories}
            variant="loss"
            onDrilldown={onDrilldown}
          />
        </div>

        <div className="md:pl-8 md:border-l md:border-[#23201C]">
          <TerminationBarGroup
            title="Wins"
            totalOverall={terminations.wins_total.overall}
            items={terminations.win_categories}
            variant="win"
            onDrilldown={onDrilldown}
          />
        </div>

        <div className="md:pl-8 md:border-l md:border-[#23201C]">
          <TerminationBarGroup
            title="Draws"
            totalOverall={terminations.draws_total.overall}
            items={terminations.draw_categories}
            variant="draw"
            onDrilldown={onDrilldown}
          />
        </div>
      </div>
    </section>
  );
}
