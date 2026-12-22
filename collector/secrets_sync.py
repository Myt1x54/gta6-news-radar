"""Secrets tab job: sync GTA 6 easter eggs + paranormal events into `secrets`.

Each run (triggered from the collect workflow, gated):
  1. Once every SECRETS_SYNC_HOURS: read the everyeasteregg.com sitemap and fetch
     only new/changed entry pages (politely, 1 req/s, capped per run).
  2. AI-enrich a capped batch of entries that have no summary yet (our own
     wording; raw source text is kept only as AI input).
  3. Apply the curated paranormal overlay (collector/data/secrets_curated.json):
     paranormal flags, verification status, disputes, extra sources, and entries
     the big aggregator doesn't have.

    python collector/secrets_sync.py            # gated
    python collector/secrets_sync.py --force    # sync sitemap now
    python collector/secrets_sync.py --no-ai    # skip enrichment
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

import db
from ai.secrets import enrich_secrets
from config import (
    SECRETS_ENRICH_BATCH,
    SECRETS_ENRICH_PER_RUN,
    SECRETS_FETCH_DELAY_SECONDS,
    SECRETS_MAX_FETCH_PER_RUN,
    SECRETS_MIN_ENRICH_GAP_MINUTES,
    SECRETS_SYNC_HOURS,
    USER_AGENT,
)
from secrets_source import SITEMAP_URL, parse_egg_page, parse_sitemap, slug_from_url

CURATED_FILE = Path(__file__).resolve().parent / "data" / "secrets_curated.json"
MAP_CREDIT = (
    "Map: YANIS v18 by YANIS & the GTA VI Mapping Community (CC BY 4.0), via Every Easter Egg"
)
MIGRATION_HINT = (
    "secrets: the secrets table doesn't exist yet. Run "
    "supabase/migrations/0003_secrets.sql in the Supabase SQL editor."
)
_YT_ID = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})")


# ---------------------------------------------------------------------------
# pure helpers (unit-tested)
# ---------------------------------------------------------------------------
def youtube_id(url: str) -> str | None:
    m = _YT_ID.search(url or "")
    return m.group(1) if m else None


def needs_fetch(stored: dict[str, Any] | None, lastmod: str | None) -> bool:
    """New page, or the sitemap says it changed since we stored it."""
    if stored is None:
        return True
    if not lastmod:
        return False
    return (stored.get("source_modified") or "") < lastmod


def build_images(parsed: dict[str, Any]) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    if parsed.get("map_image"):
        images.append(
            {
                "url": parsed["map_image"],
                "kind": "map",
                "alt": f"Map showing where {parsed['title']} is in Leonida",
                "credit": MAP_CREDIT,
                "credit_url": parsed["source_url"],
            }
        )
    for s in parsed.get("sources") or []:
        vid = youtube_id(s.get("url", ""))
        if vid and not any(i.get("video_id") == vid for i in images):
            images.append(
                {
                    "url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "kind": "photo",
                    "video_id": vid,
                    "alt": f"In-game footage of {parsed['title']} from a YouTube guide",
                    "credit": f"Video: {s.get('site') or 'YouTube'}",
                    "credit_url": s["url"],
                }
            )
    return images


def to_row(parsed: dict[str, Any], lastmod: str | None) -> dict[str, Any]:
    """Raw source facts -> secrets row. Summary/steps/requirements come later
    from AI enrichment, so a changed page resets enriched_at."""
    sources = [{"url": parsed["source_url"], "site": "everyeasteregg.com", "title": "Every Easter Egg entry"}]
    sources += parsed.get("sources") or []
    confirmed = int(parsed.get("confirmed_count") or 1)
    return {
        "slug": parsed["slug"],
        "title": parsed["title"],
        "category": parsed.get("category") or "other",
        "region": parsed.get("region"),
        "place": parsed.get("place"),
        "where_text": parsed.get("where_short"),
        "map_x": parsed.get("map_x"),
        "map_y": parsed.get("map_y"),
        "images": build_images(parsed),
        "sources": sources,
        "confirmed_count": confirmed,
        "verification": "confirmed" if confirmed >= 2 else "single_source",
        "raw_what": parsed.get("what_it_is"),
        "raw_where": parsed.get("where_long"),
        "raw_how": parsed.get("how_to"),
        "origin": "everyeasteregg",
        "source_url": parsed["source_url"],
        "source_modified": lastmod or parsed.get("last_updated"),
        "first_listed": parsed.get("first_listed"),
        "enriched_at": None,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def infer_region(
    x: float | None,
    y: float | None,
    pool: list[tuple[float, float, str]],
    k: int = 5,
    max_dist: float = 35.0,
) -> str | None:
    """Guess an area for an entry the source left unlabelled, by majority vote of
    its nearest labelled neighbours on the map. Measured ~90% accurate on the
    labelled set (leave-one-out), so the UI marks the result as approximate.
    Abstains when neighbours are far away or don't agree."""
    if x is None or y is None or not pool:
        return None
    near = sorted(((abs(px - x) ** 2 + abs(py - y) ** 2) ** 0.5, r) for px, py, r in pool)[:k]
    votes = [r for d, r in near if d <= max_dist]
    if not votes:
        return None
    top = max(set(votes), key=votes.count)
    return top if votes.count(top) >= max(2, len(votes) // 2 + 1) else None


def fill_regions(rows: list[dict[str, Any]], pool: list[tuple[float, float, str]]) -> int:
    """Set region (+region_inferred) on rows the source left without one."""
    filled = 0
    for r in rows:
        if r.get("region"):
            r["region_inferred"] = False
            continue
        guess = infer_region(r.get("map_x"), r.get("map_y"), pool)
        r["region"] = guess
        r["region_inferred"] = guess is not None
        filled += guess is not None
    return filled


def should_sync(last_sync: datetime | None, now: datetime, force: bool = False) -> bool:
    return force or last_sync is None or now - last_sync >= timedelta(hours=SECRETS_SYNC_HOURS)


def merge_sources(existing: list[dict], extra: list[dict]) -> list[dict]:
    seen = {s.get("url") for s in existing}
    return existing + [s for s in extra if s.get("url") not in seen]


def load_curated(path: Path = CURATED_FILE) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("entries", [])


def curated_fields(entry: dict[str, Any]) -> dict[str, Any]:
    """Columns a curated entry sets (only keys it actually provides)."""
    keys = (
        "title", "category", "is_paranormal", "scare_level", "summary", "reward",
        "steps", "requirements", "region", "place", "where_text", "verification",
        "verification_notes", "images",
    )
    return {k: entry[k] for k in keys if k in entry}


# ---------------------------------------------------------------------------
# stages
# ---------------------------------------------------------------------------
def sync_pages(client, http, now: datetime) -> tuple[int, int, int]:
    """Fetch new/changed entry pages (capped per run).
    Returns (fetched, failed, remaining_after_this_run)."""
    index = db.get_secret_index(client)
    sitemap = http.get(SITEMAP_URL, timeout=30)
    sitemap.raise_for_status()
    due = [
        (url, lm) for url, lm in parse_sitemap(sitemap.text)
        if needs_fetch(index.get(slug_from_url(url)), lm)
    ]
    todo = due[:SECRETS_MAX_FETCH_PER_RUN]
    remaining = len(due) - len(todo)

    rows, failed = [], 0
    for url, lm in todo:
        try:
            resp = http.get(url, timeout=30)
            resp.raise_for_status()
            parsed = parse_egg_page(resp.text, url)
            if parsed:
                rows.append(to_row(parsed, lm))
        except Exception as exc:  # noqa: BLE001 - skip this page, retry next sync
            failed += 1
            print(f"  [secrets] fetch failed {url}: {type(exc).__name__}")
        time.sleep(SECRETS_FETCH_DELAY_SECONDS)
    pool = db.get_labelled_coords(client) + [
        (r["map_x"], r["map_y"], r["region"]) for r in rows
        if r.get("region") and r.get("map_x") is not None
    ]
    fill_regions(rows, pool)
    db.upsert_secrets(client, rows)
    return len(rows), failed, remaining


def enrich_backlog(client) -> tuple[int, int, str | None]:
    """AI-write summary/steps/requirements for unenriched entries."""
    items = db.get_unenriched_secrets(client, SECRETS_ENRICH_PER_RUN)
    done = calls = 0
    last_err = None
    for i in range(0, len(items), SECRETS_ENRICH_BATCH):
        batch = items[i : i + SECRETS_ENRICH_BATCH]
        try:
            results, model, n = enrich_secrets(batch)
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"[:400]
            print(f"  [secrets] enrichment batch failed: {last_err}")
            break  # provider trouble: stop for this run, retry next run
        calls += n
        stamp = datetime.now(timezone.utc).isoformat()
        for slug, e in results.items():
            db.update_secret(
                client,
                slug,
                {
                    "summary": e.summary,
                    "steps": e.steps,
                    "reward": e.reward,
                    "requirements": e.requirements.model_dump(),
                    "is_paranormal": e.is_paranormal,
                    "scare_level": e.scare_level,
                    "enriched_at": stamp,
                },
            )
            done += 1
    return done, calls, last_err


def apply_curated(client) -> int:
    """Curated research wins over AI output: run it last, every time."""
    entries = load_curated()
    if not entries:
        return 0
    index = db.get_secret_index(client)
    applied = 0
    for e in entries:
        slug = e["slug"]
        fields = curated_fields(e)
        if slug in index:
            if e.get("sources"):
                fields["sources"] = merge_sources(db.get_secret_sources(client, slug), e["sources"])
            if fields:
                db.update_secret(client, slug, fields)
        else:
            # Not in the aggregator: a standalone curated entry.
            db.upsert_secrets(
                client,
                [
                    {
                        "slug": slug,
                        "origin": "curated",
                        "category": e.get("category", "secret"),
                        "sources": e.get("sources", []),
                        "first_listed": e.get("first_listed"),
                        "confirmed_count": max(1, len(e.get("sources", []))),
                        "enriched_at": datetime.now(timezone.utc).isoformat(),
                        **fields,
                    }
                ],
            )
        applied += 1
    return applied


def run(force: bool = False, use_ai: bool = True) -> int:
    client = db.get_client()
    now = datetime.now(timezone.utc)
    try:
        db.get_secret_index(client)
    except Exception as exc:  # noqa: BLE001
        if "secrets" in str(exc):
            print(MIGRATION_HINT)
            return 0
        raise

    do_sync = should_sync(db.get_last_run(client, "secrets", synced_only=True), now, force)
    backlog = db.count_unenriched_secrets(client) if use_ai else 0
    last_any = db.get_last_run(client, "secrets")
    gap_ok = last_any is None or now - last_any >= timedelta(minutes=SECRETS_MIN_ENRICH_GAP_MINUTES)
    if not do_sync and not (backlog and gap_ok):
        print(f"secrets: skip (synced recently, backlog {backlog})")
        return 0

    run_id = db.start_run(client, "secrets")
    errors: dict[str, Any] = {"synced": do_sync}
    fetched = failed = enriched = calls = 0

    if do_sync:
        try:
            with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as http:
                fetched, failed, remaining = sync_pages(client, http, now)
            # Only a complete pass counts as "synced", so a capped bulk load
            # carries on next run instead of waiting a day.
            errors["synced"] = remaining == 0
            errors["remaining"] = remaining
        except Exception as exc:  # noqa: BLE001
            errors["sync"] = f"{type(exc).__name__}: {exc}"[:400]
            errors["synced"] = False
    if use_ai:
        enriched, calls, ai_err = enrich_backlog(client)
        if ai_err:
            errors["ai"] = ai_err
    curated = apply_curated(client)

    print(
        f"secrets: fetched {fetched} (failed {failed}), enriched {enriched} "
        f"({calls} AI calls), curated {curated}"
    )
    db.finish_run(client, run_id, new_articles=fetched, new_stories=enriched,
                  ai_calls=calls, errors=errors)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync GTA 6 secrets")
    ap.add_argument("--force", action="store_true", help="sync the sitemap now")
    ap.add_argument("--no-ai", action="store_true", help="skip AI enrichment")
    args = ap.parse_args()
    try:
        return run(force=args.force, use_ai=not args.no_ai)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
