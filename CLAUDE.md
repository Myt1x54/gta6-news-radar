# CLAUDE.md — GTA 6 News Radar

> Project memory. Read this first every session. Update it at the end of every
> work session and every phase so the next session can pick up exactly here.

## Project summary

A **private** ($0-budget, 1–2 users) web app that automatically collects GTA 6
news, de-duplicates and clusters it into "stories", uses AI to summarize / score
/ suggest YouTube video ideas, ranks everything on a dashboard, and emails the
user when something big breaks. Built for a part-time GTA 6 news researcher who
feeds a YouTube content creator.

Full original brief: [docs/PROJECT_BRIEF.md](docs/PROJECT_BRIEF.md).

## Hard constraints (do not violate)

- **$0 budget.** Everything on a free tier, no credit card. If something would
  cost money, STOP and tell the user.
- **Public GitHub repo.** NEVER commit secrets. Keys live in GitHub Secrets or a
  local `.env` (gitignored). `.env.example` documents names only.
- **1–2 users.** Keep it simple; don't over-engineer for scale.
- **Backend independent of frontend** (so a future mobile app can reuse Supabase
  DB + Auth). Website is an installable PWA.
- **Prefer RSS/JSON feeds over HTML scraping.** Respect robots.txt, send a clear
  User-Agent, don't hammer sites.
- Ask before adding a paid service, a major dependency, or changing the stack.

## Tech stack

- **Scheduler:** GitHub Actions cron (collect every 10 min; youtube every 2–3 h;
  digest daily 04:00 UTC = 09:00 PKT).
- **Collector:** Python 3.12 — feedparser, httpx, rapidfuzz, trafilatura,
  supabase-py, pydantic, PyYAML.
- **DB + Auth:** Supabase (Postgres + Auth), free tier, 500 MB limit.
- **AI primary:** Google Gemini free tier, Flash/Flash-Lite only (model in
  `GEMINI_MODEL` env var). **AI fallback:** Groq (OpenAI-compatible) on 429/error.
- **Frontend:** Next.js (App Router) + TypeScript + Tailwind on Cloudflare Pages, PWA.
- **On-demand AI:** serverless function (Cloudflare Pages Function or Supabase
  Edge Function) so the AI key never reaches the browser.
- **Email:** Gmail SMTP + App Password, wrapped in a swappable `send_email()`.
- **YouTube trends:** YouTube Data API v3 (10k units/day) + channel RSS feeds.

## Architecture

```
GitHub Actions (10 min)   → collector/run.py           → Supabase
GitHub Actions (2–3 h)    → collector/youtube_trends.py → Supabase
GitHub Actions (daily)    → collector/daily_digest.py   → email
Next.js dashboard (Cloudflare Pages, PWA) ← reads Supabase (RLS, authenticated)
serverless fn "Generate more ideas" ← calls AI server-side
```

Collector pipeline: fetch sources → normalize to `articles` → skip seen URLs →
cluster duplicates into `stories` → AI-enrich NEW stories → compute `rank_score`
→ email alert if score ≥ threshold.

## Repo structure

```
/collector          run.py, youtube_trends.py, daily_digest.py, sources.yaml,
                    config.py, requirements.txt, ai/, email/, tests/
/web                Next.js app (not started yet)
/supabase/migrations  0001_initial_schema.sql
/.github/workflows  collect.yml, youtube.yml, digest.yml (not created yet)
/docs               PROJECT_BRIEF.md
CLAUDE.md  README.md  .env.example  .gitignore
```

## Key commands

> Nothing is runnable end-to-end yet (Phase 1 = setup only).

```bash
# Collector (from repo root, once Python + deps installed)
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -r collector/requirements.txt
python collector/run.py                 # (Phase 2) run the collector once

# Tests
pytest collector/tests

# Web (once scaffolded in Phase 5)
cd web && npm install && npm run dev

# Supabase migrations — run 0001_initial_schema.sql in the Supabase SQL editor,
# or with the Supabase CLI:  supabase db push
```

## Env vars & secrets (names only — see .env.example)

Collector / CI: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY`,
`GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `SMTP_HOST`,
`SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `ALERT_TO`, `YOUTUBE_API_KEY`,
`USER_AGENT`, `APP_TIMEZONE`, `ALERT_THRESHOLD`.

Frontend (Phase 5, `web/.env.local`): `NEXT_PUBLIC_SUPABASE_URL`,
`NEXT_PUBLIC_SUPABASE_ANON_KEY` (+ the serverless function's own AI key server-side).

The `SUPABASE_SERVICE_ROLE_KEY` is used ONLY by the collector and must never
reach the browser.

## Current Status

**Phase 1 (Setup) — COMPLETE.** **Phase 2 (Collector v1) — COMPLETE & VERIFIED
LIVE.** On 2026-09-24 a live run inserted **318 articles** into Supabase, synced
20 sources, and logged the run. Supabase project ref: `zudiuiezmcqxwsdnsbpb`.
User's `.env` has SUPABASE_URL + service_role + anon keys. `supabase` pip pkg
installed locally.

Phase 2 done:
- `collector/normalize.py` — URL normalization, url_hash, GTA6 keyword filter
  (boundary-safe regex; "gta vi" won't match "gta vice city").
- `collector/fetchers.py` — `parse_feed` (rss/google_news/youtube_rss),
  `parse_reddit`, `fetch_source` (reddit supports both .rss and .json).
- `collector/sources.py` — load/validate sources.yaml.
- `collector/db.py` — Supabase service-role client, sync_sources, dedupe by
  url_hash, insert_articles (upsert), runs logging, source health.
- `collector/run.py` — orchestrator: fetch → relevance filter → normalize →
  dedupe (in-run + vs DB) → insert. Flags: `--dry-run`, `--limit N`. Reddit
  politeness delay + 429 retry.
- Tests (15, all passing): normalize/relevance, feed+reddit parsing, build_rows
  filtering/dedupe.
- **Dry-run result:** ~389 GTA6 candidates from 20 enabled sources.

**Phase 3 (Clustering + AI enrichment + ranking) — COMPLETE & VERIFIED LIVE**
(2026-09-25). Live run: 318 articles → 293 stories, 24 enriched via
`gemini:gemini-3.5-flash-lite`, 45 video ideas, ranked (top 62.3). New modules:
- `collector/clustering.py` — rapidfuzz title clustering (assign_clusters).
- `collector/ranking.py` — weighted rank_score + freshness half-life.
- `collector/ai/` — schema.py (pydantic), prompt.py, providers.py (gemini/groq
  lazy), enrich.py (fallback + retry-once + JSON validation).
- `collector/processing.py` — DB stages: cluster_and_store, enrich_new_stories,
  rerank_recent.
- `run.py` extended: after insert → cluster → enrich (cap 24/run) → rerank.
  New flag `--no-ai`. Reddit OAuth wired (uses token if creds present, else .rss).
- 31 tests total, all passing.

**Phase 4 (GitHub Actions cron) — COMPLETE & VERIFIED LIVE** (2026-09-25). User
pushed to a public GitHub repo, added the 4 required secrets, and the `collect`
workflow ran GREEN via manual dispatch (now on the */10 schedule).
`.github/workflows/collect.yml`
(*/10 cron + workflow_dispatch, concurrency guard, 8-min timeout, pip cache,
Python 3.12). `run.py` now returns exit 0 on flaky-source errors (only hard
errors fail CI). `config.py` `_env()` treats empty secrets as unset so only the
4 required secrets are mandatory (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY,
GEMINI_API_KEY, GROQ_API_KEY). README Step 7 has exact secret list + how to test
via the Actions "Run workflow" button.

**Phase 5 (Dashboard) — COMPLETE & DEPLOYED LIVE ON VERCEL** (2026-09-25) at
gta6-news-radar.vercel.app (repo Myt1x54/gta6-news-radar). Login, ranked feed,
story detail all working with real data. Gotcha hit + fixed: NEXT_PUBLIC_* env
vars must be set in Vercel BEFORE build (they're inlined at build time); missing
them → 500 "URL and Key are required". Env vars now set + redeployed.
`web/` = Next.js 16 (App Router) + React 19 + Tailwind 4 + TypeScript. Uses
`@supabase/ssr` (browser client `lib/supabase/client.ts`, server client
`lib/supabase/server.ts`, `proxy.ts` for session refresh + route gating —
Next 16 renamed middleware→proxy). Pages: `/login` (email+password), `/` (ranked
feed with sort/category/status/score/time filters + expandable video ideas +
inline status buttons), `/story/[id]` (AI output, video ideas, sources w/ links,
notes editor, status). Uses the public ANON key only (RLS enforces). `npm run
build` passes; login page + auth gating verified live via preview. `.claude/
launch.json` has a `web` dev-server config (port 3000). web/.env.local holds
NEXT_PUBLIC_SUPABASE_URL + ANON key (gitignored). Auth user exists:
abdulmoiz56898@gmail.com.

**Phase 6 (Email) — COMPLETE & VERIFIED LIVE** (2026-09-25). Sent a real test
email + a real 5-story digest to abdulmoiz56898@gmail.com via Gmail SMTP. Modules:
- `collector/emailer/sender.py` — `send_email()` (Gmail SMTP starttls, strips
  spaces from App Password), `email_configured()`. Swappable provider.
- `collector/emailer/templates.py` — `render_alert_email`, `render_digest_email`
  (inline-styled mobile HTML, HTML-escaped, links to DASHBOARD_URL/story/<id>).
- `collector/alerts.py` — `send_breaking_alerts()`: enriched stories with
  rank>=threshold & alerted_at null, within 48h; quiet hours (PKT via zoneinfo,
  UTC+5 fallback) HOLD; cap MAX_ALERTS_PER_HOUR=5 stories/hr; bundles all into
  ONE email/run; sets alerted_at. `is_quiet_hour()` handles midnight wrap.
- `collector/daily_digest.py` — top DIGEST_TOP_N (5) stories last 24h + best idea
  per story + trend topics; own `digest` run row.
- `run.py` calls alerts after rerank (non-fatal try/except).
- Workflows: collect.yml now passes SMTP_* + DASHBOARD_URL (alerts fire from
  collect); new `digest.yml` (cron 0 4 * * * = 09:00 PKT + dispatch).
- `config.DASHBOARD_URL` added. `tzdata` added to requirements.
- 46 tests total (added test_alerts, test_email_templates), all passing.
- **ACTION NEEDED: user must add SMTP secrets to GitHub** (SMTP_HOST, SMTP_PORT,
  SMTP_USER, SMTP_PASS, ALERT_TO) so CI email works — README Step 7.

**Phase 7 (YouTube trends) — COMPLETE & VERIFIED LIVE** (2026-09-25). Live run
stored 40 trending videos (101 units used, soft cap 3000/day). Modules:
- `collector/youtube_api.py` — search_recent (search.list=100u), fetch_video_stats
  (videos.list=1u/50 ids), compute_velocity (views/hr), extract_topic_keywords
  (self-contained tokenizer, drops GTA/filler stopwords), parse_* (pure/testable).
- `collector/youtube_trends.py` — job: search GTA 6 last 48h → stats → velocity +
  keywords → youtube_trends table; logs units in runs.errors.youtube_units.
- `db.py` — insert_youtube_trends, get_recent_trends, get_trending_keywords
  (frequency-ranked). `processing._recent_trend_topics` now uses it (feeds AI
  prompt). `processing._trend_match` + rerank now compute youtube_trend_match
  (headline vs trending tokens: >=2 shared=1.0, 1=0.6, else 0) → into rank_score.
- Web: `web/app/trending/page.tsx` (top videos by velocity + tracked-creator
  uploads) + Header nav (Feed | Trending). Build passes.
- Workflow `.github/workflows/youtube.yml` (cron 0 */3 * * * + dispatch).
- 5 new tests (test_youtube) → 49 total, all passing.
- **ACTION NEEDED: add YOUTUBE_API_KEY as a GitHub secret** so youtube.yml runs.

**Phase 8 (Polish) — COMPLETE** (2026-09-25). All build/tests pass.
- **Housekeeping:** `db.delete_old_articles`/`delete_old_trends`; run.py deletes
  articles >60d + trends >14d each run (config ARTICLE_RETENTION_DAYS=60,
  TRENDS_RETENTION_DAYS=14).
- **Settings-driven ranking:** `rerank_recent` now reads `settings.weights`
  (falls back to config RANK_WEIGHTS). Alert threshold already from settings.
- **PWA:** `web/public/manifest.webmanifest` + generated icons
  (`web/public/icons/*.png`, made with Pillow), layout metadata (manifest, icons,
  appleWebApp, viewport themeColor). Installable; app already responsive.
- **"Generate more ideas":** `web/app/api/generate-ideas/route.ts` (POST, auth via
  server supabase client, Gemini REST → Groq fallback, inserts video_ideas
  generated_on_demand=true). Button `GenerateIdeasButton.tsx` on story page.
  Both REST paths verified (Gemini 503-transient but well-formed; Groq 200).
- **Settings page:** `web/app/settings/page.tsx` + `SettingsForm.tsx` (edit alert
  threshold, email on/off, ranking weights) writes settings table. Header nav now
  Feed | Trending | Settings.
- Web env: server-side GEMINI_API_KEY/GROQ_API_KEY added to web/.env.local.
- **ACTION NEEDED: add `GEMINI_API_KEY` + `GROQ_API_KEY` to Vercel** (normal env,
  not NEXT_PUBLIC) so the button works in production — README Step 8.
- Skipped (deferred): clustering AI tie-breaker (optional, lexical clustering
  deemed good enough).

**Ideas tab (2026-12-16) — LIVE. PIVOTED to GAMEPLAY ideas (user request):** the
user does NOT want news ideas (Feed tab covers news). Ideas = classic GTA YouTube
gameplay formats for IDEAS_GAME (default "GTA 6"): challenge, side_activity,
stunt, experiment, comparison, showcase, roleplay. Prompt forbids news; news
stories are no longer an input. Signals = 4 YouTube searches ("<game> challenge"
/ "<game> gameplay" x Shorts/medium, relevanceLanguage=en, ~404 units/batch) +
keywords from those videos + recent pitches + feedback. Category stored in
`based_on.category` (no schema change). Score calibration: at most 2 ideas 9+.
Migration 0002 run by user; first gameplay batch generated + verified (14 ideas).
A news batch auto-generated by the pre-pivot code was deleted (untouched rows).
Details of the original build below (news-specific bits superseded):
- `supabase/migrations/0002_channel_ideas.sql` — `channel_ideas` table (batch_at,
  kind long|short, title, hook, angle, outline jsonb, why_now, potential 0-10,
  based_on {trends, story_ids}, status new|saved|used|skipped) + RLS.
- `collector/ai/ideas.py` — planning prompt (criteria: demand/velocity, gap,
  freshness, honesty re leaks, English GTA 6 channel fit; long 8-15min w/ 4-6
  beats, Shorts <=60s w/ 3-4 beats), pydantic schema, Gemini→Groq, retry on bad
  JSON, wait+retry once on 503/429, MAX_OUTPUT_TOKENS=16000.
- `collector/channel_ideas.py` — gate: generate only if latest batch >11h old
  AND no attempt in last 60 min (protects YT quota); `--force` overrides.
  Signals: 2 YouTube searches (videoDuration short + medium, relevanceLanguage=en,
  48h, ~202 units) split by real duration (Shorts <=180s, long >=240s), trending
  keywords, top 12 stories (refs S1..), last 30 pitched titles (no repeats),
  used/saved/skipped feedback. Falls back to stored trends if YT fails. Deletes
  unsaved ideas >30d. Logs `ideas` run (errors.ai shown on page).
- `youtube_api.py`: search_recent(duration, language), fetch_video_stats
  (with_duration), parse_iso_duration; trends job rows unchanged.
- Scheduling: `ideas` job added to collect.yml (parallel job, rides the
  cron-job.org 10-min trigger; exits in seconds unless due) → ≥2 batches/day.
  `ideas.yml` = manual forced refresh (workflow_dispatch).
- Web: `/ideas` page (latest batch Long-form + Shorts, saved across batches,
  updated/next-refresh, last-failure banner, migration hint) + `IdeaCard.tsx`
  (potential badge, hook, why-now, expandable plan, Save/Used/Skip, Copy).
  Header nav Feed | Ideas | Trending | Settings (brand text hidden on mobile).
- Config: IDEAS_REFRESH_HOURS=11, IDEAS_MIN_RETRY_MINUTES=60, 6 long + 8 shorts.
- 12 new tests (test_channel_ideas) → 61 total. Dry run verified: 14 ideas via
  gemini-3.5-flash-lite from live YT + stories.

**Secrets tab (2026-12-23) — LIVE.** 508 rows loaded (496 aggregator + 12 curated). Paranormal/scary events,
easter eggs and secrets with location, requirements, map image and steps.
- Data: everyeasteregg.com (robots/content-signals allow ai-input; sitemap of
  ~496 `/egg/` pages, lastmod-driven refetch). Parser `collector/secrets_source.py`.
  Their text is AI-rewritten (`collector/ai/secrets.py`), raw_* columns are AI
  input only, never displayed.
- `collector/secrets_sync.py`: sync (≤150 pages/run, 1 req/s; `synced` only when
  backlog is 0) → kNN region fill for "unknown" areas (`region_inferred`, shown
  as "≈", ~90% LOO accuracy) → enrich 64/run → `apply_curated` LAST every run.
- `collector/data/secrets_curated.json`: our own research, wins over AI.
  Paranormal flags + scare levels (0-3), disputes (verification=disputed + notes:
  ghost-ship timing, La Llorona vs "White Lady", Belpoint safe 4242 vs 731997,
  Pennywise lift/time, Gliding Man = rumour) and 12 standalone entries the
  aggregator lacked (Karen/Lake Bonner killer, messages in a bottle, Christmas
  house, John Wick Gauntlet, Cellerica jet, Selkie Hole, Deserted Home, drain
  Kalaga, Rick Ross mansion, gnome village, Coil car trap, Liberty City postcard).
  Gap check method: compare GTA Scoop's easter-egg index against cited sources.
- Images: map crops (YANIS v18 community map, CC BY 4.0, credited) + YouTube
  thumbnails. gtadb tiles are hotlink-blocked (403) — don't bypass.
- Web: `/secrets` (4 views w/ counts, search, area/progress/sort, night-only,
  URL-synced filters, found progress bar, Show 30 more) + `/secrets/[slug]`.
  FoundToggle writes `user_status`. Nav: Feed | Ideas | Secrets | Trending | Settings.
- Jobs: `secrets` job in collect.yml (gated, exits fast) + manual `secrets.yml`.
- Migration 0003 run by user; first load done from a local page cache. AI
  rewrite backfills 64/run via the collect cron (~1h to finish). Fixed a
  pre-existing bug: groq SDK 0.11 rejects `max_completion_tokens` → use
  `max_tokens` (also fixed the Ideas job's Groq fallback).

**Glitches & Tricks tab (2026-12-25) — LIVE (116 rows loaded).**
116 entries: 18 glitches (works/reported/patched), 61 official cheats, 30
tricks, 4 bugs, 3 fakes/scams. All write-ups in our own words.
- `collector/data/glitches_curated.json` — the content. Cheats parsed from GTA
  Scoop and cross-checked: all 61 D-pad codes match LeoniHub exactly.
- Status source: LeoniHub tracker (leonihub.com/en/glitches/, robots allows).
  `collector/glitches_source.py` parses `main section[id] article[id]` (h3,
  .status-badge, dl State/Effect/You need, `#src-N` refs). Article id =
  our `source_key`. Once a row has a source_key, the TRACKER owns
  status/status_note/last_tested/confidence (curated file can't override).
- `collector/glitches_sync.py` (gate 20h): apply curated → sync tracker (status
  changes set status_changed_at; unknown items inserted as origin=tracker) →
  AI write-up for new ones (`collector/ai/glitches.py`, 16/run).
- Runs as a 2nd step of the `secrets` job in collect.yml (`if: !cancelled()`),
  manual `glitches.yml`. Migration `0004_glitches.sql` (kind, status, code...).
- Web: `/glitches` (views Working | Cheats | Tricks | Patched/fake/bugs | All,
  colour+icon+text status, D-pad arrow keys for codes, save-first banner,
  type/progress/sort filters, URL-synced) + `/glitches/[slug]` (status panel,
  code, effect, needs, steps, warning, sources). `FoundToggle` generalised
  (table/onValue/labels). Nav: Feed | Ideas | Secrets | Glitches | Trending | Settings.
- No images: glitches aren't location-based and no licensed media exists;
  auto-matched YouTube thumbnails were rejected (money-glitch videos are often
  clickbait/scams). Kotaku/games.gg/insider-gaming bot-block — not bypassed.

**Second sources + warning emails (2026-12-25) — LIVE.** First run: Scoop 60 of
162 judged (cap 60/run, rest over the next daily syncs), tips 19, news 9.
LESSON: title-only triage + "when unsure, null" let ~12 renamed duplicates in
(Christine, Pet Sematary, Red Hulk...). Fixed: shortlist = title UNION full-text
matches, AI sees `title | summary`, prompt expects duplicates. Cleaned with
`recheck_discoveries.py` (manual `recheck.yml`, dry run unless apply=true):
net +10 secrets (518), +2 news glitches (118). Triage is a bit non-deterministic
— eyeball new `origin=gtascoop/news` rows occasionally.
- `supabase/migrations/0005_second_sources.sql`: origin `gtascoop` (secrets),
  `news` (glitches), table `discovery_seen` (each candidate judged once:
  added / merged / rejected).
- `collector/discovery.py`: parsers for GTA Scoop's easter-egg index (162 h3
  finds under "Easter eggs"/"Secrets", "Unconfirmed claims" skipped), LeoniHub
  /en/tips/ (19 article ids), glitch headlines from our own `articles` (7 days).
- `collector/ai/dedupe.py`: AI triage vs a fuzzy shortlist of existing entries
  (a `match` not on the shortlist is discarded). Match -> add the source (secrets:
  confirmed_count+1, single_source -> confirmed; disputed untouched). New -> row.
- Secrets: new GTA Scoop finds fetch the full guide (1 req/s) as AI input, go
  through the normal enrichment backlog. Glitches: new tips -> tricks (AI
  write-up); headline-only glitches -> status `reported`, NO steps (link out,
  never invent a method); if the tracker later lists it, `adoptable_news_row`
  (fuzzy >= 80) hands that row to the tracker instead of adding a duplicate.
  `curated_row` now merges sources so curated re-apply keeps added sources.
- `collector/health.py`: `check_counts` (0 items or < 60% of last run's count,
  stored in runs.errors.counts), `report` (ONE email per job, repeat only after
  20 h or when a new problem appears; logged as runs job='warning'), `watchdog`
  (from run.py every 10 min: secrets/glitches >48 h, youtube >12 h, digest/ideas
  >30 h without a run). SMTP env added to the secrets/glitches workflow steps.

**YouTube sources (2026-12-31) — BUILT, awaiting migration 0007.** Client
feedback: glitches had no locations, he had to find YouTube videos himself.
YouTube is now a source for glitches, tricks AND secrets. (0006 made a
`glitch_videos` table that never got data; 0007 drops it.)
- Tables (`0007_youtube_sources.sql`): `yt_videos` (one row per video: stats,
  topic glitch|trick|secret, Gemini `analysis`, comment counts/verdict, scam
  flag, status active|rejected) + `video_links` (video -> glitch_slug OR
  secret_slug, with start_s, place/region/location_how, location_at_s,
  location_confidence, steps [{at_s,text}]). One compilation video can link
  to many secrets, each at its own timestamp. `secrets.video_id` + origin
  `youtube` added.
- `collector/youtube_sources.py`, rides collect.yml (job `youtube-sources`,
  25-min timeout), runs ONE due topic per trigger. Run jobs `yt_glitch` (12 h),
  `yt_secret` + `yt_trick` (24 h). Manual `yt-sources.yml` (topic + `probe`
  video id = dry run, writes nothing).
  - glitch: 7 searches (21 days, viewCount, incl. outfit glitches now — client
    wanted them) + 4 targeted for glitches with no video -> prefilter -> dedupe
    triage (match or new origin=youtube) -> comments (newest 100 + top 50, AI
    labels; creator + bot comments never count; 5-min budget) -> verdict ->
    Gemini watches <=4 videos (first 15 min, fps 0.5) -> link gets place +
    timestamps -> glitch gets video_id, place/region/location_how if missing;
    youtube/news-origin also get steps + status from comments.
  - secret / trick: searches ("easter eggs", "secret locations", "paranormal",
    "tips and tricks"...) + targeted for secrets with no place -> Gemini
    watches <=4 / <=2 per day (first 30 min, fps 0.25) and LISTS every item
    with start_s + location -> triage per item vs our entries -> link, or new
    row (new secrets need a location; tricks get steps). Secrets keep their own
    write-up; a video only fills place/region when unknown/inferred, adds a
    source, and single_source -> confirmed once 2+ sites.
- Quota: ~3,600 YouTube units/day extra (total ~5,100 of 10,000). Gemini
  video ~5 h/day of the free 8 h. Comment TEXT never stored; deleted videos
  removed each run; unwatched secret/trick videos + rejected rows purged after
  30 days.
- Web: `lib/videos.ts` (selects, flattenLinks/withVideos, VERDICT, sort,
  youtubeUrl with &t=), `components/VideoPanel.tsx` (youtube-nocookie player,
  "Jump to where the spot is shown", Open on YouTube, timestamped steps,
  comment check for glitch videos, other videos with ↗ links). Glitch cards:
  thumbnail + 📍 line + 💬 verdict + "▶ YouTube" link; secret cards: video
  thumbnail when no map image + "▶ YouTube" link. Pages fall back to no videos
  if 0007 isn't run.

**ALL 8 PHASES COMPLETE.** Remaining user actions: add SMTP_* + YOUTUBE_API_KEY
GitHub secrets; add GEMINI/GROQ keys to Vercel. Optional future: Reddit OAuth,
clustering AI tie-breaker, raise alert threshold once reddit+youtube signals mature.

**To run the collector live:** `python collector/run.py` (add `--no-ai` to skip
enrichment). AI backfill spreads 24 stories/run until all are enriched.
`python collector/recluster.py` rebuilds all stories after clustering changes.

## Decisions Log

- **2026-09-24 — Gemini default model = `gemini-3.5-flash-lite`.** The brief's
  era 2.5 models are now access-restricted to prior users, so a fresh API key
  can't use them. 3.5 Flash-Lite is GA, cheapest, and built for high-volume/low
  latency — ideal for batched story enrichment. `gemini-3-flash-preview` is a
  more capable free-tier alternative if quality is lacking. Model is env-driven
  (`GEMINI_MODEL`) so it's a one-line change. (Verified via ai.google.dev docs.)
- **2026-09-24 — Groq default = `llama-3.3-70b-versatile`.** Needs verification
  against current Groq free models before Phase 3 (see Known Issues).
- **2026-09-24 — RLS policy: authenticated users get full access to all tables.**
  Fine for 1–2 trusted private users; the collector bypasses RLS via service role.
- **2026-09-24 — Ranking weights + freshness half-life live in `collector/config.py`
  AND mirrored in the `settings` table** (so the dashboard can eventually tune
  them without a deploy). config.py holds the code defaults for now.
- **2026-09-24 — `collector/email/` renamed to `collector/emailer/`** (Phase 2).
  Because run.py is run as a script, `collector/` goes on sys.path and a folder
  named `email` shadows Python's stdlib `email`, breaking httpx. Deviates from
  the brief's suggested name for correctness.
- **2026-09-24 — Rockstar Newswire RSS disabled** — no public feed exists
  anymore (all URLs 404). Official news covered via Rockstar's YouTube + Google
  News searches.
- **2026-09-25 — Frontend host: Vercel instead of Cloudflare Pages** (deviates
  from the brief). Why: the dashboard is a server-rendered Next.js App Router app
  (SSR + auth middleware/proxy + cookies). Vercel runs Next.js natively — one
  import from GitHub, zero config, free Hobby tier is plenty for 1–2 users.
  Cloudflare Pages would need an SSR adapter + Edge-runtime tweaks (more setup
  and gotchas). Constraint from user: **keep the app free of Vercel-only
  features** (no Vercel KV/Blob/Edge Config/Cron/Analytics) so relocating stays
  easy — it currently uses none. **If we ever move to Cloudflare, use the
  OpenNext adapter `@opennextjs/cloudflare`, NOT the deprecated
  `@cloudflare/next-on-pages`.**
- **2026-09-25 — Breaking alerts: no quiet hours + threshold 65** (per user).
  Quiet-hours hold removed — alerts fire 24/7. Threshold lowered 75→65 because
  reddit-engagement + youtube-trend weights (0.10 each = 20% of score) currently
  contribute 0, so live rank_score maxes ~67 (measured: 421 enriched stories,
  max 66.8, only 8 ≥60, 1 ≥65, 0 ≥70). 75 would never fire. Value stored in the
  `settings` table (read first) + config/.env fallback. Raise toward 70-75 once
  Phase 7 (youtube) + reddit engagement are live and scores rise.
- **2026-09-24 — Reddit uses `.rss` not `.json`** — `.json` is bot-walled for
  datacenter IPs (403/HTML interstitial). `.rss` works but omits upvote/comment
  counts. Engagement will be added later via free Reddit OAuth (script app).

## Known Issues / TODO

- [ ] **User manual setup** not done yet (Supabase, keys, secrets) — see README §Setup.
- [x] **YouTube creator channels added** (2026-09-24): Rockstar Games, GTA Series
      Videos, TGG, GhillieMaster, MrBossFTW, Broughy1322, DarkViperAU. Channel IDs
      resolved from each channel page. **Tez2 skipped** — @Tez2 on YouTube is an
      unrelated channel ("jasmineee"); the GTA leaker Tez2 is on X, not YouTube.
- [x] **Groq model verified** (2026-09-24 via models API): `llama-3.3-70b-versatile`
      is gone. Available chat models: `openai/gpt-oss-120b` (chosen default),
      `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`. Set in .env + config default.
- [x] Confirmed feed URLs resolve (Phase 2 dry-run). Exceptions below.
- [ ] **Reddit reliability (CONFIRMED problem):** even with a 5s throttle + 429
      retry, the live run got only 1 of 3 Reddit feeds (others 403/429). Reddit
      blocks datacenter IPs hard; GitHub Actions will be worse. **Proper fix =
      Reddit OAuth (free "script" app)** → reliable access + restores upvote/
      comment counts. Recommended as first task of Phase 3. Needs user to create
      the app (REDDIT_CLIENT_ID/SECRET).
- [~] **Clustering improved (Phase 3.1, 2026-09-25):** switched from raw
      token_set_ratio@85 to significant-token matching (strip generic gta/6/
      rockstar words; match ANY cluster member; share>=2 tokens AND (jaccard>=
      0.45 OR fuzzy>=77)). Rebuilt: 341 articles -> 261 stories, main event now
      a 26-article cluster (was ~6 splits). Params in config.py. `recluster.py`
      rebuilds after tuning. RESIDUAL: ~4-5 of top-15 are still the same event
      split by pricing/wording ("$399 swag box" vs "£349.99 premium box") —
      lexical ceiling. Next lever = optional AI tie-breaker for borderline
      pairs (user to decide; adds AI cost/complexity).
- [ ] **Reddit OAuth coded but not yet live-tested** — activates when the user
      adds REDDIT_CLIENT_ID/SECRET. Falls back to .rss until then.
- [ ] **GitHub cron is throttled (CONFIRMED 2026-09-25).** Scheduled `collect`
      runs DO fire but GitHub free/public repos heavily throttle `*/10` crons —
      observed gaps of 2h and 5h (runs at 3:43, 5:56, 11:03 AM PKT), not 10 min.
      This is a GitHub limitation; no yaml change fixes it. **Solution: external
      cron (cron-job.org, free) POSTing to the GitHub `workflow_dispatch` API
      every 10 min** (workflow_dispatch is not throttled). Needs a fine-grained
      GitHub PAT (repo: gta6-news-radar, Actions: read+write) stored IN
      cron-job.org (not in our repo). The `schedule:` block stays as a fallback.
      Endpoint: POST /repos/Myt1x54/gta6-news-radar/actions/workflows/collect.yml/dispatches
      body {"ref":"main"}. Alt (no external svc): a self-looping workflow — hacky,
      rejected for now. STATUS: RESOLVED 2026-09-25 — cron-job.org job set up,
      test run returned 204 (actions=write confirmed), firing collect every 10 min
      via the API. Authorization header must be `Bearer <PAT>` (raw token → 401).
      The `schedule:` block stays as fallback.
- [x] **Vercel access RESOLVED (2026-09-25).** The PRODUCTION domain
      `https://gta6-news-radar.vercel.app` is already public (verified anonymously
      — shows our Supabase login, no Vercel SSO). The user was opening a
      per-deployment URL (`...-hash-myt1x54s-projects.vercel.app`), which Vercel
      always protects. The "Vercel Authentication" toggle is greyed ("additional
      permissions") but irrelevant. **Always share the production domain, not
      deployment URLs.**
- [ ] **GitHub 60-day auto-disable hit digest + youtube (2026-11-30).** GitHub
      disables `schedule:` workflows after 60 days of no commits. ~late Nov (60
      days after the 2026-09-25 commits) it disabled `digest.yml` + `youtube.yml`
      — both stopped ~5 days (youtube last ran ~5.6d ago, digest ~4.9d ago). User
      re-enabled them. `collect` was UNAFFECTED (cron-job.org dispatches it via
      workflow_dispatch, immune to the disable). **Permanent fix: add cron-job.org
      jobs for digest.yml (daily) + youtube.yml (every 3h) via workflow_dispatch,
      OR commit periodically (any push resets the 60-day clock).** As of 2026-11-30
      the system is healthy: collect running (last 3 min ago), 19,320 stories /
      18,934 enriched.
- [ ] **Stories accumulate forever (2026-11-30):** housekeeping deletes old
      ARTICLES (>60d) + trends (>14d) but NOT stories. 19,320 stories after ~2
      months (~300/day net). Fine for Supabase 500MB now; add story retention
      (e.g. delete stories with status new/rejected older than N days) if it grows.
- [ ] **web dev server must use webpack, not Turbopack** on this machine. Next 16
      Turbopack DEV fails to resolve `@swc/helpers/_/_interop_require_*` (500s),
      while the production `next build` (also Turbopack) resolves them fine.
      `.claude/launch.json` runs `next dev --webpack`. Cloudflare uses the
      production build, so deploy is unaffected. Root cause looks like a
      Turbopack-dev + @swc/helpers exports bug (not our code).
- [ ] **npm on this machine occasionally extracts packages incompletely**
      (hit missing next type files + apparent @swc/helpers gaps). Fix when seen:
      `npm cache clean --force` + delete node_modules + `npm install`.
- [ ] **Hydration warning in the user's Opera** (`MetadataWrapper hidden`) is
      browser-extension interference (dev overlay only). The one real risk —
      relative timestamps using Date.now() — is fixed via `components/TimeAgo.tsx`
      (client-only render).
- [ ] **Kotaku feed** SSL-handshake-times-out from the dev sandbox; likely a
      local network quirk — recheck on GitHub Actions, disable if it persists.
- [ ] **YouTube channel filtering:** broad channels (GTA Series Videos, TGG,
      MrBossFTW) often yield 0 GTA6 items via keyword filter; that's expected.
      Competitor-upload tracking (all uploads) is a separate Phase 7 flow.
- [ ] Pin/verify Python dep versions install cleanly on 3.12 in CI (dev machine
      runs 3.14, which works).
- [ ] Decide serverless host for "Generate more ideas" (Cloudflare Pages Function
      vs Supabase Edge Function) in Phase 8.
```
