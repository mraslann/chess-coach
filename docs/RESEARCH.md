# Chess Coach — Validated Research & Technical Constraints

Concise reference of verified external constraints gathered during product discovery (2026-12-02).

---

## 1. Competitive Landscape Summary
- **Chess.com Game Review / Coach:** Market default, polished UX, Diamond paywall, Chess.com-only, shallow templated coach blurbs, weak cross-game synthesis.
- **Lichess (+ Maia):** Best free unlimited Stockfish analysis, open-source UI (`chessground`), Insights, human-like Maia bots. No conversational coaching or structured plans.
- **Chessdock (\$7.99/mo, \$59.99/yr):** Auto-syncs Chess.com + Lichess, plain-language AI turning-point reviews, spaced-repetition puzzles & opening drills from mistakes.
- **Chessalyz (\$4.99–\$25/mo):** Auto-syncs Chess.com + Lichess, Socratic AI coach ("Matty") asking what the player thought before showing lines, flashcards, "Play It Out" endgame bots.
- **The Chess Coach Pro (\$5.99/mo, \$19.99/yr):** Mobile/desktop puzzle (5.7M) & course app with cloud reviews and BYOK Gemini key support.
- **Aimchess (Chess.com-owned):** Strongest macro statistical weakness profiler (time trouble, conversion, openings) + targeted routines, but dashboard-heavy and non-conversational.
- **DecodeChess:** Deep symbolic/text explanations of threats and plans per move; dense UX.
- **ChessMonitor (\$5.90–\$44.90/mo) / LotusChess (~\$45/yr) / Noctie:** Niche leaders in multi-account/OTB prep, gamified opening/endgame drills, and human-like sparring respectively.

**Takeaway:** Single-game reviews and custom puzzle generation are table stakes. Honest **baseline vs. recent longitudinal trend analysis** (with statistical confidence guards) paired with **tool-grounded conversational coaching** and **calm, editorial UX** is the clearest differentiation path.

---

## 2. Chess.com & Lichess API Constraints

### Chess.com Published-Data API (PubAPI)
- **Auth:** Public, read-only REST (JSON/PGN). No OAuth or API key needed.
- **Mandatory Header:** Must include a custom `User-Agent` with app name and contact info (default HTTP clients receive `403 Forbidden`).
- **Sync Mechanism:** No webhooks. Poll monthly archives (`GET /pub/player/{username}/games/{YYYY}/{MM}`) using `ETag` / `Last-Modified` conditional requests.
- **Rate Limits:** Serial requests are lightly throttled; bursts trigger `429 Too Many Requests` (stay well under ~100 req/min with backoff).
- **Data Included:** Clock times (`[%clk H:MM:SS]`) are embedded in archive PGNs by default. **Engine evaluations (`[%eval]`) are NOT included** — local Stockfish analysis is required.
- **ToS & IP Rules:** Commercial companion apps are allowed, MUST state *"not affiliated with Chess.com"*, MUST NOT copy Chess.com board colors, piece sets, sounds, move glyphs, or trademarked feature names (e.g., *"Game Review"*), and MUST NOT scrape HTML or inject live-game assistance.

### Lichess API (Future Adapter Reference)
- **Auth:** Public reads allowed; OAuth 2.0 PKCE or Personal Access Token for private games / higher throughput.
- **Sync Mechanism:** Incremental NDJSON streaming via `GET /api/games/user/{username}?since=...&clocks=true&evals=true&opening=true`. No outbound webhooks (uses persistent event stream for live events).
- **Rate Limits:** **1 concurrent request at a time**; pause a **full 60 seconds** upon receiving `429`.

---

## 3. Amazon Ergo (Ergo-1.0) & LLM Provider Findings

### Amazon Ergo (`Amazon-FMR/Ergo`)
- **Specs:** 1.1T total / 55B active MoE, 1M-token context window, 128K max output, **text-only**, native **always-on reasoning** (cannot disable chain-of-thought).
- **License:** Open-weights with AUP; commercial use & fine-tuning permitted (separate commercial agreement only if >\$20M/yr MaaS revenue).
- **Self-Hosting:** **Infeasible for personal/indie scale** — weights are ~626 GB (MXFP4), ~1.17 TB (MXFP8), ~2.22 TB (BF16).
- **Amazon Bedrock Pricing & Speed:** \$1.00 / 1M input, **\$0.03 / 1M cached input**, \$3.00 / 1M output, 400+ output tok/s on Trainium3, zero data retention.
- **Strengths for Chess Coach:** Cheap long-context prompt caching + strong agentic tool-use benchmarks (DeepSWE 74.2%, AutomationBench-AA 70.0).
- **Risks to Benchmark:** Post-trained heavily for software engineering (Amazon notes lower general/non-coding scores and weaker first-attempt accuracy vs. top closed models); forced reasoning increases output token cost/latency on short conversational turns.

### Zero-Cost Starting Paths for User
- **Google AI Studio (Gemini API):** Free tier available for Flash / Flash-Lite models (rate-limited per project; prompts may be used by Google on free tier). Active **Google AI Pro** subscribers can link their account to claim monthly promotional Google Cloud credits toward paid Gemini API tiers.
- **AWS Free Tier (Bedrock):** New AWS accounts receive \$100–\$200 in credits (valid 6 months), usable for testing Amazon Ergo (`amazon.ergo-1.0`) on Bedrock.

---

## 4. Hosting Constraints (Without a Personal Server)
- Native Stockfish is CPU-bound and long-running → **not suitable for serverless functions** (Vercel/Lambda/Cloudflare Workers).
- **Local Docker Compose** on the user's PC costs \$0/mo and gives best Stockfish throughput.
- **Always-on cloud options later (\$0–\$7/mo):**
  - *PaaS split:* Cloudflare Pages/Vercel (free static frontend) + Railway/Fly.io (~\$5/mo Docker container with auto-sleep) + Neon/Supabase (free Postgres).
  - *Single VPS:* Hetzner Cloud (~€4/mo) or DigitalOcean (\$6/mo) running the same `docker-compose.yml` with Caddy/Tailscale.
