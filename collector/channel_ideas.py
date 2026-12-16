"""Ideas tab job: plan long-form + Shorts ideas for the creator's channel.

Runs from the collect workflow every 10 minutes but only does work when the
latest batch is older than IDEAS_REFRESH_HOURS (so at least twice a day), and
never more than once per IDEAS_MIN_RETRY_MINUTES (so a failing run can't burn
YouTube quota). Signals: GTA 6 Shorts and long videos trending in the last 48h
(split by real duration), trending keywords, top-ranked news stories, and the
creator's used/saved/skipped history.

    python collector/channel_ideas.py           # only if a refresh is due
    python collector/channel_ideas.py --force   # always generate a batch
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

import db
import youtube_api
from ai.ideas import IdeasBatch, build_ideas_prompt, generate_ideas
from config import (
    IDEAS_LONG_COUNT,
    IDEAS_MIN_RETRY_MINUTES,
    IDEAS_REFRESH_HOURS,
    IDEAS_RETENTION_DAYS,
    IDEAS_SHORT_COUNT,
    LONG_MIN_SECONDS,
    SHORTS_MAX_SECONDS,
    YOUTUBE_API_KEY,
    YOUTUBE_LOOKBACK_HOURS,
)
from normalize import is_gta6_relevant

SEARCH_QUERY = "GTA 6"
MIGRATION_HINT = (
    "ideas: the channel_ideas table doesn't exist yet. Run "
    "supabase/migrations/0002_channel_ideas.sql in the Supabase SQL editor."
)


# ---------------------------------------------------------------------------
# pure helpers (unit-tested)
# ---------------------------------------------------------------------------
def should_generate(
    latest_batch: datetime | None,
    last_attempt: datetime | None,
    now: datetime,
    *,
    refresh_hours: float = IDEAS_REFRESH_HOURS,
    retry_minutes: float = IDEAS_MIN_RETRY_MINUTES,
    force: bool = False,
) -> tuple[bool, str]:
    if force:
        return True, "forced"
    if latest_batch and now - latest_batch < timedelta(hours=refresh_hours):
        age = (now - latest_batch).total_seconds() / 3600
        return False, f"latest batch is {age:.1f}h old"
    if last_attempt and now - last_attempt < timedelta(minutes=retry_minutes):
        mins = (now - last_attempt).total_seconds() / 60
        return False, f"last attempt was {mins:.0f}m ago"
    return True, "no batches yet" if latest_batch is None else "refresh due"


def split_by_format(rows: list[dict[str, Any]], top_n: int = 12) -> tuple[list[dict], list[dict]]:
    """Split videos into (long_form, shorts) by real duration, best velocity
    first, preferring titles that actually mention GTA 6."""
    rows = [r for r in rows if r.get("view_velocity")]
    longs = [r for r in rows if (r.get("duration_s") or 0) >= LONG_MIN_SECONDS]
    shorts = [
        r for r in rows
        if r.get("duration_s") is not None and 0 < r["duration_s"] <= SHORTS_MAX_SECONDS
    ]

    def pick(items: list[dict]) -> list[dict]:
        items = sorted(items, key=lambda r: r["view_velocity"], reverse=True)
        relevant = [r for r in items if is_gta6_relevant(r.get("title"))]
        return (relevant if len(relevant) >= 3 else items)[:top_n]

    return pick(longs), pick(shorts)


def assign_story_refs(stories: list[dict[str, Any]]) -> tuple[list[dict], dict[str, str]]:
    """Give each story a short ref (S1, S2, ...) for the prompt; return the
    stories with refs and a ref -> story id map."""
    with_refs, ref_map = [], {}
    for i, s in enumerate(stories, start=1):
        ref = f"S{i}"
        with_refs.append({**s, "ref": ref})
        ref_map[ref] = s["id"]
    return with_refs, ref_map


def ideas_to_rows(
    batch: IdeasBatch,
    batch_at: datetime,
    model: str,
    ref_map: dict[str, str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind, items, cap in (
        ("long", batch.long_form, IDEAS_LONG_COUNT),
        ("short", batch.shorts, IDEAS_SHORT_COUNT),
    ):
        for idea in [i for i in items if i.title.strip()][:cap]:
            rows.append(
                {
                    "batch_at": batch_at.isoformat(),
                    "kind": kind,
                    "title": idea.title.strip()[:200],
                    "hook": idea.hook.strip() or None,
                    "angle": idea.angle.strip() or None,
                    "outline": idea.outline[:8],
                    "why_now": idea.why_now.strip() or None,
                    "potential": idea.potential,
                    "based_on": {
                        "trends": idea.trend_refs[:6],
                        "story_ids": [ref_map[r] for r in idea.story_refs if r in ref_map],
                    },
                    "status": "new",
                    "ai_model_used": model,
                }
            )
    return rows


def _is_missing_table(exc: Exception) -> bool:
    return "channel_ideas" in str(exc)


# ---------------------------------------------------------------------------
# network
# ---------------------------------------------------------------------------
def gather_youtube(http, now: datetime) -> tuple[list[dict], list[dict], int]:
    """Two searches (Shorts-length and 4-20 min videos) + one stats call."""
    after = (now - timedelta(hours=YOUTUBE_LOOKBACK_HOURS)).isoformat()
    short_ids, u1 = youtube_api.search_recent(
        http, YOUTUBE_API_KEY, SEARCH_QUERY, after, duration="short", language="en"
    )
    medium_ids, u2 = youtube_api.search_recent(
        http, YOUTUBE_API_KEY, SEARCH_QUERY, after, duration="medium", language="en"
    )
    ids = list(dict.fromkeys(short_ids + medium_ids))
    rows, u3 = youtube_api.fetch_video_stats(
        http, YOUTUBE_API_KEY, ids, now, with_duration=True
    )
    longs, shorts = split_by_format(rows)
    return longs, shorts, u1 + u2 + u3


# ---------------------------------------------------------------------------
# job
# ---------------------------------------------------------------------------
def run(force: bool = False) -> int:
    client = db.get_client()
    now = datetime.now(timezone.utc)

    try:
        latest = db.get_latest_ideas_batch_at(client)
    except Exception as exc:  # noqa: BLE001
        if _is_missing_table(exc):
            print(MIGRATION_HINT)
            return 0
        raise

    ok, reason = should_generate(latest, db.get_last_run_started(client, "ideas"), now, force=force)
    if not ok:
        print(f"ideas: skip ({reason})")
        return 0
    print(f"ideas: generating ({reason})")

    run_id = db.start_run(client, "ideas")
    errors: dict[str, Any] = {}
    units = 0
    longs: list[dict] = []
    shorts: list[dict] = []

    if YOUTUBE_API_KEY:
        try:
            with httpx.Client() as http:
                longs, shorts, units = gather_youtube(http, now)
        except Exception as exc:  # noqa: BLE001 - quota / network: fall back below
            errors["youtube"] = f"{type(exc).__name__}: {exc}"[:500]
    if not longs and not shorts:
        # Fall back to the trend snapshots the youtube job already stored.
        longs = db.get_recent_trends(client, hours=24, limit=15)

    stories, ref_map = assign_story_refs(db.get_idea_stories(client, hours=48, limit=12))
    system, user = build_ideas_prompt(
        long_videos=longs,
        short_videos=shorts,
        keywords=db.get_trending_keywords(client, hours=24, top_n=20),
        stories=stories,
        recent_titles=db.get_recent_idea_titles(client, limit=30),
        feedback=db.get_idea_feedback(client, limit=25),
        n_long=IDEAS_LONG_COUNT,
        n_short=IDEAS_SHORT_COUNT,
    )

    ai_calls = 0
    stored = 0
    try:
        batch, model, ai_calls = generate_ideas(system, user)
        stored = db.insert_channel_ideas(client, ideas_to_rows(batch, now, model, ref_map))
        print(
            f"ideas: stored {stored} ideas ({len(batch.long_form)} long, "
            f"{len(batch.shorts)} shorts) via {model} | signals: {len(longs)} long "
            f"videos, {len(shorts)} shorts, {len(stories)} stories | {units} YT units"
        )
    except Exception as exc:  # noqa: BLE001
        errors["ai"] = f"{type(exc).__name__}: {exc}"[:500]
        print(f"ideas: generation failed: {errors['ai']}")

    try:
        db.delete_old_ideas(client, IDEAS_RETENTION_DAYS)
    except Exception:  # noqa: BLE001
        pass

    db.finish_run(
        client,
        run_id,
        new_articles=0,
        new_stories=stored,
        ai_calls=ai_calls,
        errors={"youtube_units": units, **errors},
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Plan long-form + Shorts channel ideas")
    ap.add_argument("--force", action="store_true", help="generate even if a batch is recent")
    args = ap.parse_args()
    try:
        return run(force=args.force)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
