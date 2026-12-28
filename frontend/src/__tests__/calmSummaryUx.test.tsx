import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type {
  CoachNextStepsResponse,
  KeySignal,
  TrainingImpactResponse,
  WindowPartitionSummary,
} from "../api/types";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { CoachNextStepsContent } from "../components/overview/CoachNextStepsStrip";
import { KeySignalsSection } from "../components/overview/KeySignalsSection";
import { VerifiedImpactSection } from "../components/train/VerifiedImpactSection";

function makeSignal(idx: number): KeySignal {
  return {
    signal_id: `sig-${idx}`,
    category: "results",
    direction: idx % 2 === 0 ? "regression" : "improvement",
    headline: `Takeaway headline ${idx}`,
    detail: `Short detail ${idx}`,
    overall_value: 50 + idx,
    recent_value: 45 + idx,
    delta: idx % 2 === 0 ? -3.2 : 4.1,
    unit: "%",
    confidence: "moderate",
    drilldown: {
      label: `Filter ${idx}`,
      expected_count: 10,
      analyzed_only: true,
    } as KeySignal["drilldown"],
  } as KeySignal;
}

const SAMPLE_PARTITION = {
  window: "last_30_games",
  total_archive_games: 100,
  overall_games: 100,
  overall_analyzed: 90,
  recent_games: 30,
  recent_analyzed: 28,
  baseline_games: 70,
  baseline_analyzed: 62,
  unrated_games_in_slice: 0,
} as WindowPartitionSummary;

describe("Approach A: CollapsibleSection", () => {
  it("hides children when defaultOpen is false and shows them when defaultOpen is true", () => {
    const closedHtml = renderToStaticMarkup(
      createElement(CollapsibleSection, {
        title: "How games end",
        summary: "10W · 2D · 8L",
        defaultOpen: false,
        children: createElement("div", null, "Hidden body content"),
      })
    );
    expect(closedHtml).toContain("How games end");
    expect(closedHtml).toContain("10W · 2D · 8L");
    expect(closedHtml).toContain('aria-expanded="false"');
    expect(closedHtml).not.toContain("Hidden body content");

    const openHtml = renderToStaticMarkup(
      createElement(CollapsibleSection, {
        title: "How games end",
        summary: "10W · 2D · 8L",
        defaultOpen: true,
        children: createElement("div", null, "Visible body content"),
      })
    );
    expect(openHtml).toContain('aria-expanded="true"');
    expect(openHtml).toContain("Visible body content");
  });
});

describe("Approach A: Overview Summary focus & takeaways", () => {
  it("renders a single Today's focus hero CTA and quiet Also ready links only when >1 step", () => {
    const multiData: CoachNextStepsResponse = {
      summary_line: "Based on your last 30 games, here's where to focus next.",
      steps: [
        {
          id: "train-hung_piece",
          category: "train",
          title: "Drill Undefended piece from your games",
          reason: "Work toward today's 10-drill goal (10 left).",
          metric_badge: "Today: 0 of 10",
          action: {
            kind: "train_theme",
            label: "Open Train · Undefended piece",
            theme_key: "hung_piece",
          },
        },
        {
          id: "rep-leak",
          category: "repertoire",
          title: "Fix your Van t Kruijs Opening leak",
          reason: "As White, you played Qh5 in 45 games.",
          metric_badge: "45 games",
          action: {
            kind: "repertoire_tree",
            label: "Drill leak in Repertoire Tree",
            color: "white",
            moves_uci: ["e2e3"],
          },
        },
      ],
    };

    const multiHtml = renderToStaticMarkup(
      createElement(CoachNextStepsContent, {
        data: multiData,
        onNavigateAction: () => {},
      })
    );
    expect(multiHtml).toContain("Today&#x27;s focus");
    expect(multiHtml).toContain("Drill Undefended piece from your games");
    expect(multiHtml).toContain("Also ready");
    expect(multiHtml).toContain("Fix your Van t Kruijs Opening leak");

    const singleHtml = renderToStaticMarkup(
      createElement(CoachNextStepsContent, {
        data: { ...multiData, steps: [multiData.steps[0]] },
        onNavigateAction: () => {},
      })
    );
    expect(singleHtml).toContain("Today&#x27;s focus");
    expect(singleHtml).not.toContain("Also ready");
  });

  it("limits Key takeaways to top 3 by default with a Show all toggle and omits confidence suffix", () => {
    const signals = [1, 2, 3, 4, 5].map(makeSignal);
    const html = renderToStaticMarkup(
      createElement(KeySignalsSection, {
        signals,
        partition: SAMPLE_PARTITION,
        onDrilldown: () => {},
      })
    );
    expect(html).toContain("Key takeaways");
    expect(html).toContain("Takeaway headline 1");
    expect(html).toContain("Takeaway headline 3");
    expect(html).not.toContain("Takeaway headline 4");
    expect(html).toContain("Show all 5 takeaways");
    expect(html).not.toContain("moderate confidence");
  });
});

describe("Approach A: Train Progress in live games progressive disclosure", () => {
  it("collapses Progress in live games into a 1-line summary bar by default when themes exist", () => {
    const impact: TrainingImpactResponse = {
      min_games_required: 10,
      analyzed_games_total: 122,
      practiced_themes_count: 2,
      mastered_drills_total: 1,
      themes: [
        {
          theme_key: "hung_piece",
          label: "Undefended piece",
          category: "tactics",
          metric_kind: "motif_game_rate_pct",
          higher_is_better: false,
          drills_total: 50,
          drills_practiced: 3,
          drills_mastered: 0,
          attempts_total: 3,
          clean_solve_rate_pct: 66.7,
          first_practiced_at: "2026-12-15T00:00:00Z",
          n_before: 100,
          n_after: 22,
          before_value: 58.0,
          after_value: 54.5,
          delta: -3.5,
          status: "ok",
          confidence: "low",
          verdict: "early_trend",
          verdict_label: "Early trend",
          status_note: "58.0% (n=100) → 54.5% (n=22, -3.5%) since Dec 15.",
          study_guide_slug: null,
          drilldown: null,
        },
      ],
      suggested_themes: [],
    };

    const collapsedHtml = renderToStaticMarkup(
      createElement(VerifiedImpactSection, {
        impact,
        loading: false,
        error: null,
        onRetry: () => {},
        onDrillTheme: () => {},
        onDrilldown: () => {},
      })
    );
    expect(collapsedHtml).toContain("Progress in live games");
    expect(collapsedHtml).toContain("1 theme tracked");
    expect(collapsedHtml).toContain('aria-expanded="false"');
    expect(collapsedHtml).not.toContain("Undefended piece");

    const expandedHtml = renderToStaticMarkup(
      createElement(VerifiedImpactSection, {
        impact,
        loading: false,
        error: null,
        defaultExpanded: true,
        onRetry: () => {},
        onDrillTheme: () => {},
        onDrilldown: () => {},
      })
    );
    expect(expandedHtml).toContain('aria-expanded="true"');
    expect(expandedHtml).toContain("Undefended piece");
  });
});
