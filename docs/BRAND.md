# ChessCoach — Brand Direction & Design System

**Status:** Approved (2026-12-03, `ADR-010`)

ChessCoach is a **quiet study instrument** built around one conviction: the chessboard and the ideas inside your games own the room. Every control, filter, and diagnostic recedes until asked for.

---

## 1. Brand Emblem & Wordmark

- **Emblem ("Sightline Knight"):** A crisp architectural `24×24` framed geometric knight silhouette in warm alabaster (`#EFECE6`) inside a thin muted-brass (`#C89B54`) rounded frame on deep charcoal (`#1B1916` / `#141311`), accented by a single brass sightline eye dot (`#C89B54`).
  - Top studio bar size: `22px`
  - Onboarding focal size: `36px`
  - App icon / favicon: inline SVG matching the Sightline Knight mark
- **Wordmark:** Two-weight tight-tracked proportional lockup in `Figtree`:
  - **`Chess`** (`700` bold, `#EFECE6`) + **`Coach`** (`400` regular, `#B6B0A6`), tracking `-0.025em`.
- **Strict IP Hygiene:** Zero copied Chess.com visual motifs, colors, piece sets, glyphs, or trademarked terms (never use `"Game Review"`). Always state non-affiliation respectfully (`"Chess Coach is an independent tool and is not affiliated with Chess.com."`).

---

## 2. Typography

- **Primary & Only Typeface:** Self-hosted **`Figtree`** (`@fontsource/figtree`, weights `400`, `600`, `700`), bundled offline with Vite.
- **Numerals:** OpenType `font-variant-numeric: tabular-nums` on all ratings, clocks, ECO codes, move numbers, dates, and pagination counts.
- **Hard Rules:**
  - **Zero monospace fonts anywhere** in CSS, markup, or code tokens.
  - **Zero developer micro-jargon** in user-facing copy (no `v0.1`, no `Spec 002`, no `39 plies`, no `"Coming next"` / `"Overview — Soon"` placeholder chrome).

---

## 3. Warm Study Room Material Palette

Zero pure `#000000`, zero neon accents, zero decorative gradients, zero drop-shadow card stacks.

| Role | Token / Hex | Usage |
|---|---|---|
| **Canvas** | `#121110` | Primary study room surface behind the hero board |
| **Chrome** | `#161513` | `52px` Top Studio Bar |
| **Rail Surface** | `#151412` | Collapsible Game Rail |
| **Popover / Modal** | `#1A1916` / `#1B1A17` | On-demand popovers and confirmation dialogs |
| **Active / Control** | `#22201C` / `#211F1B` | Selected game row, subtle interactive controls |
| **Hairline Splits** | `#272420` / `#201E1A` | `1px` architectural boundaries & row dividers |
| **Alabaster Ink** | `#EFECE6` | Primary text, headings, SAN moves, active clocks |
| **Secondary Ink** | `#8E887E` / `#9A948A` | Metadata, openings, opponent clocks |
| **Muted Ink** | `#68635B` / `#736D65` | Dates, move numbers, time controls, legal notice |
| **Tournament Brass** | `#C89B54` | Single disciplined accent (emblem frame, ECO code, active row bar, sync hairline, primary onboarding CTA) |
| **Outcomes** | `W` `#68A27E` · `L` `#CA6C6C` · `D` `#8E887E` | Thin `2px` left edge bar + bold letter (zero pastel pill badges) |
| **Birch & Walnut Board** | `#DFD5C5` light · `#8C6F55` dark | Bespoke non-Chess.com `chessground` board squares |
| **Last-Move Highlight** | `#D6C68E` light · `#A1894F` dark | Muted warm brass square tint |

---

## 4. Three-Tier Workspace Hierarchy

1. **Primary Hero Stage (~75% of desktop viewport):** Large `~480–520px` chessboard with aligned player/clock bars, single crisp opening header, and full-height two-column proportional scoresheet right beside the board (ready to welcome Stockfish evaluation bars and AI Coach tabs in Specs 002–005).
2. **Quiet Collapsible Supporting Rail:** `268px–316px` left Game Rail with clean **2-line scannable rows** (5 high-signal fields, zero 6-column table truncation). Toggle smoothly with `Games (N)` or keyboard shortcut `L` to enter **Focus Mode**.
3. **On-Demand Popovers:** Multi-criteria Filters (Speed, Side, Result, inclusive UTC date range), sync diagnostics, Stockfish health, account actions (`Sync latest games`, `Full archive refresh`, `Unlink account…`), and non-affiliation notice live cleanly inside Radix Popovers until requested — while critical errors (`CHESSCOM_USER_AGENT` missing, partial/failed sync) surface immediately as clear non-blocking inline banners.
