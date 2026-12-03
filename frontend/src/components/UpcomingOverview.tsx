interface UpcomingOverviewProps {
  onBackToGames: () => void;
}

export function UpcomingOverview({ onBackToGames }: UpcomingOverviewProps) {
  return (
    <section
      aria-labelledby="upcoming-overview-heading"
      className="flex-1 min-w-0 bg-[#141311] overflow-y-auto px-6 py-8 sm:px-10 sm:py-10"
    >
      <div className="max-w-[620px]">
        <div className="text-xs font-semibold text-[#C49A5C] mb-2">
          Coming soon
        </div>

        <h1
          id="upcoming-overview-heading"
          className="study-display text-[26px] leading-tight text-[#EAE6DF]"
        >
          Overview &amp; player trends
        </h1>

        <p className="mt-3 text-[14.5px] leading-relaxed text-[#A39D93]">
          Longitudinal trend comparisons are not active yet in this foundation
          release. Your games, board positions, and move clocks are already
          stored canonically so engine evaluation and coaching can run directly
          on your existing archive.
        </p>

        <div className="mt-8 border-t border-[#26231F] divide-y divide-[#26231F]">
          <div className="py-4 grid grid-cols-1 sm:grid-cols-[136px_1fr] gap-2 sm:gap-4">
            <span className="text-xs font-semibold text-[#7C766D]">
              Next up
            </span>
            <div>
              <h2 className="text-[14px] font-semibold text-[#EAE6DF]">
                Local Stockfish analysis
              </h2>
              <p className="mt-1 text-[13.5px] leading-relaxed text-[#918B81]">
                Background move-by-move evaluations, win-probability swings,
                opening, middlegame, and endgame scoring, and time-trouble
                detection.
              </p>
            </div>
          </div>

          <div className="py-4 grid grid-cols-1 sm:grid-cols-[136px_1fr] gap-2 sm:gap-4">
            <span className="text-xs font-semibold text-[#7C766D]">
              Player trends
            </span>
            <div>
              <h2 className="text-[14px] font-semibold text-[#EAE6DF]">
                Baseline vs. recent play
              </h2>
              <p className="mt-1 text-[13.5px] leading-relaxed text-[#918B81]">
                Compare your recent 30 games against your all-time baseline
                across openings, game phases, winning-position conversion, and
                clock habits — with clear sample-size thresholds.
              </p>
            </div>
          </div>

          <div className="py-4 grid grid-cols-1 sm:grid-cols-[136px_1fr] gap-2 sm:gap-4">
            <span className="text-xs font-semibold text-[#7C766D]">
              Coaching
            </span>
            <div>
              <h2 className="text-[14px] font-semibold text-[#EAE6DF]">
                Interactive board &amp; grounded AI Coach
              </h2>
              <p className="mt-1 text-[13.5px] leading-relaxed text-[#918B81]">
                Explore candidate lines directly on the board and ask an
                engine-verified coach why a critical move went wrong or how it
                connects to recurring habits across your history.
              </p>
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={onBackToGames}
          className="mt-6 h-8 px-3.5 rounded-[3px] bg-[#25231F] hover:bg-[#2E2B26] border border-[#35312B] text-xs font-semibold text-[#EAE6DF] transition-colors"
        >
          ← Back to Games
        </button>
      </div>
    </section>
  );
}
