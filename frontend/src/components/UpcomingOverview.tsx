import { ArrowLeft } from "lucide-react";

interface UpcomingOverviewProps {
  onBackToGames: () => void;
}

const PLANNED_MILESTONES = [
  {
    title: "Local engine evaluation",
    description:
      "Deterministic Stockfish analysis of imported games, move accuracy measurements, phase segmentation, and blunder detection run locally on your machine.",
  },
  {
    title: "Baseline vs. Recent comparisons",
    description:
      "Honest trend comparisons across openings, opening/middlegame/endgame phases, winning-position conversion, and time-trouble habits.",
  },
  {
    title: "Minimum sample-size guards",
    description:
      "Every trend metric will display exact sample counts and withhold claims when your filtered history is too small to draw a reliable conclusion.",
  },
] as const;

export function UpcomingOverview({ onBackToGames }: UpcomingOverviewProps) {
  return (
    <section
      aria-labelledby="upcoming-overview-heading"
      className="max-w-3xl bg-surface border border-hairline rounded-md p-6 sm:p-8"
    >
      <div className="flex flex-wrap items-center gap-2.5 mb-3">
        <h1
          id="upcoming-overview-heading"
          className="font-serif text-2xl sm:text-[28px] font-medium text-ink-primary"
        >
          Overview &amp; Trends
        </h1>
        <span className="inline-flex items-center rounded px-2 py-0.5 text-xs bg-subtle text-ink-muted border border-hairline">
          Upcoming milestone
        </span>
      </div>

      <p className="text-sm sm:text-[15px] leading-relaxed text-ink-muted mb-6">
        Longitudinal performance trends are not enabled yet in this foundation
        release. Your imported standard chess games and clock histories are
        already being stored canonically so upcoming engine evaluation and trend
        analysis can run directly on your existing archive.
      </p>

      <div className="border-t border-hairline pt-5 space-y-4">
        <h2 className="font-serif text-lg font-medium text-ink-primary">
          Planned for upcoming releases
        </h2>

        <dl className="space-y-3.5 text-sm">
          {PLANNED_MILESTONES.map((milestone) => (
            <div
              key={milestone.title}
              className="border-l-2 border-hairline pl-4"
            >
              <dt className="font-medium text-ink-primary">
                {milestone.title}
              </dt>
              <dd className="text-ink-muted mt-0.5 leading-relaxed">
                {milestone.description}
              </dd>
            </div>
          ))}
        </dl>
      </div>

      <div className="mt-7 pt-5 border-t border-hairline">
        <button
          type="button"
          onClick={onBackToGames}
          className="inline-flex items-center gap-2 px-3.5 py-2 text-sm font-medium rounded border border-hairline bg-surface text-ink-primary hover:bg-subtle transition-colors"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          <span>Back to Game Library</span>
        </button>
      </div>
    </section>
  );
}
