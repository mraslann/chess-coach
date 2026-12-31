# Chess Study Room — Brand Direction & Design System

**Status:** Active (Updated for **Chess Study Room** rebrand & Calm Summary-First UX; originally approved `ADR-010`)

Chess Study Room is a **quiet study instrument** built around one conviction: the chessboard and the ideas inside your games own the room. Every control, filter, and diagnostic recedes until asked for.

---

## 1. Brand Emblem & Wordmark

- **Emblem ("Sightline Knight"):** A crisp architectural `24×24` framed geometric knight silhouette in warm alabaster (`#EFECE6`) inside a thin muted-brass (`#C89B54`) rounded frame on deep charcoal (`#1B1916` / `#141311`), accented by a single brass sightline eye dot (`#C89B54`).
  - Top studio bar size: `22px`
  - Onboarding / sign-in focal size: `36px`
  - App icon / favicon: `/icons/sightline-knight.svg` and generated PWA PNGs (`180`, `192`, `512`, maskable)
- **Wordmark:** Two-weight tight-tracked proportional lockup in `Figtree`:
  - **`Chess`** (`700` bold, `#EFECE6`) + **`Study Room`** (`400` regular, `#B6B0A6`), tracking `-0.025em`.
- **Strict IP Hygiene:** Zero copied Chess.com or Lichess visual motifs, colors, piece sets, glyphs, or trademarked terms (never use `"Game Review"` or `"Brilliant"`). Always state non-affiliation respectfully (`"Chess Study Room is an independent tool and is not affiliated with Chess.com or Lichess."`).

---

## 2. Typography

- **Primary & Only Typeface:** Self-hosted **`Figtree`** (`@fontsource/figtree`, weights `400`, `600`, `700`), bundled offline with Vite.
- **Numerals:** OpenType `font-variant-numeric: tabular-nums` on all ratings, clocks, ECO codes, move numbers, dates, and counts.
- **Hard Rules:**
  - **Zero monospace fonts anywhere** in CSS, markup, or user-facing tokens.
  - **Zero developer micro-jargon** in user-facing copy (no `v0.1`, no `Spec 002`, no `39 plies`, no placeholder `"Coming soon"` chrome).
  - **Calm, honest coaching tone:** Plain English, no hype, no guilt-inducing backlog counters (daily training uses a calm local-day 10-drill goal rather than total overdue counts).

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
| **Tournament Brass** | `#C89B54` | Single disciplined accent (emblem frame, ECO code, active row bar, sync hairline, primary CTA) |
| **Outcomes** | `W` `#68A27E` · `L` `#CA6C6C` · `D` `#8E887E` | Thin `2px` left edge bar + bold letter (zero pastel pill badges) |
| **Birch & Walnut Board** | `#DFD5C5` light · `#8C6F55` dark | Bespoke non-Chess.com `chessground` board squares |
| **Last-Move Highlight** | `#D6C68E` light · `#A1894F` dark | Muted warm brass square tint |

---

## 4. Calm Summary-First Workspace Hierarchy

1. **Overview as Calm Entry Point:** `Overview → Summary` leads with a single hero **Today's focus** card plus quiet secondary links, top-3 key takeaways, and a collapsible `Filters` drawer so the page never feels cluttered.
2. **Progressive Disclosure Across Lenses:** Secondary diagnostics (How games end, Endgame Playbook, Tilt/Fatigue, live-game progress breakdown, full phase guide libraries) start collapsed behind quiet 1-line summary bars (`CollapsibleSection`) until opened.
3. **Board-First Game Stage:** In `Games` and `Train`, the chessboard owns ~75% of the desktop viewport with aligned player/clock bars, scoresheet, and a collapsible left Game Rail (`L` for Focus Mode).
4. **On-Demand Popovers & Floating Tour:** Account actions, sync status, Stockfish controls, and filters live inside Radix Popovers; newcomers get a lightweight floating tab tour anchored to the navigation bar.
