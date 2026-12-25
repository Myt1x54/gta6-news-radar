"""Glitches & Tricks tab job.

Each run (triggered from the collect workflow, gated to ~once a day):
  1. Apply our curated list (collector/data/glitches_curated.json): glitches,
     the official cheats and gameplay tricks, written in our own words.
  2. Read the LeoniHub glitch tracker: update the status of glitches we track
     (works -> patched, ...) and add any new ones it lists.
  3. AI write-up for new tracker entries (the source's wording is never shown).

    python collector/glitches_sync.py           # gated
    python collector/glitches_sync.py --force   # check the tracker now
    python collector/glitches_sync.py --no-ai
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

import time

import db
import discovery
import health
from ai import dedupe
from ai.glitches import enrich_glitches
from config import GLITCHES_ENRICH_PER_RUN, GLITCHES_SYNC_HOURS, USER_AGENT
from glitches_source import TRACKER_URL, parse_tracker, raw_text

CURATED_FILE = Path(__file__).parent / "data" / "glitches_curated.json"
MIGRATION_HINT = (
    "glitches: table missing - run supabase/migrations/0004_glitches.sql in the "
    "Supabase SQL editor, then re-run."
)
TRACKER_SITE = {"url": TRACKER_URL, "site": "leonihub.com", "title": "LeoniHub glitch tracker"}

# Columns the tracker owns once a row is linked to it (curated file can't override).
STATUS_FIELDS = ("status", "status_note", "last_tested", "confidence")
CURATED_KEYS = (
    "kind", "category", "title", "summary", "effect", "steps", "requirements", "warning",
    "code", "unlock", "place", "status", "status_note", "last_tested", "confidence",
    "notes", "images", "sources", "source_key", "first_listed",
)
CURATED_DEFAULTS: dict[str, Any] = {
    "kind": "glitch", "category": "other", "summary": None, "effect": None, "steps": [],
    "requirements": {}, "warning": None, "code": None, "unlock": None, "place": None,
    "status": "reported", "status_note": None, "last_tested": None, "confidence": "single",
    "notes": None, "images": [], "sources": [], "source_key": None, "first_listed": None,
}


# ---------------------------------------------------------------------------
# pure helpers (tested)
# ---------------------------------------------------------------------------
def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def should_sync(last: datetime | None, now: datetime, force: bool = False) -> bool:
    return force or last is None or now - last >= timedelta(hours=GLITCHES_SYNC_HOURS)


def merge_sources(existing: list[dict], extra: list[dict]) -> list[dict]:
    seen = {s.get("url") for s in existing}
    return existing + [s for s in extra if s.get("url") not in seen]


def load_curated(path: Path = CURATED_FILE) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("entries", [])


def curated_row(entry: dict[str, Any], existing: dict[str, Any] | None) -> dict[str, Any]:
    """Row to upsert for a curated entry. Once the tracker owns a row's status,
    the curated file no longer overrides it."""
    row = {k: entry[k] for k in CURATED_KEYS if k in entry}
    row["slug"] = entry["slug"]
    row["origin"] = "curated"
    if existing and existing.get("source_key"):
        for k in STATUS_FIELDS:
            row.pop(k, None)
    if existing and "sources" in row:
        # keep sources other jobs added (tracker refs, news reports)
        row["sources"] = merge_sources(row["sources"], existing.get("sources") or [])
    return row


def tracker_update(item: dict[str, Any], existing: dict[str, Any], now_iso: str) -> dict[str, Any]:
    """Fields to change on a tracked row (empty if nothing changed)."""
    fields: dict[str, Any] = {}
    if existing.get("status") != item["status"]:
        fields["status"] = item["status"]
        fields["status_changed_at"] = now_iso
    fields["status_note"] = item.get("state")
    fields["confidence"] = item["confidence"]
    if item.get("last_tested"):
        fields["last_tested"] = item["last_tested"]
    merged = merge_sources(existing.get("sources") or [], [TRACKER_SITE, *item["sources"]])
    if merged != (existing.get("sources") or []):
        fields["sources"] = merged
    return fields


def new_tracker_row(item: dict[str, Any], today: str) -> dict[str, Any]:
    return {
        "slug": slugify(item["title"]),
        "source_key": item["key"],
        "kind": item["kind"],
        "title": item["title"],
        "status": item["status"],
        "status_note": item.get("state"),
        "last_tested": item.get("last_tested"),
        "confidence": item["confidence"],
        "sources": [TRACKER_SITE, *item["sources"]],
        "origin": "tracker",
        "raw_text": raw_text(item),
        "enriched_at": None,
        "first_listed": today,
    }


# ---------------------------------------------------------------------------
# stages
# ---------------------------------------------------------------------------
def apply_curated(client) -> int:
    entries = load_curated()
    index = db.get_glitch_index(client)
    now = datetime.now(timezone.utc).isoformat()
    new_rows = []
    for e in entries:
        existing = index.get(e["slug"])
        row = curated_row(e, existing)
        if existing:
            slug = row.pop("slug")
            db.update_glitch(client, slug, row)
        else:
            # Same columns on every row so the bulk insert is uniform;
            # written by us, so no AI pass needed.
            new_rows.append({**CURATED_DEFAULTS, **row, "enriched_at": now})
    if new_rows:
        db.upsert_glitches(client, new_rows)
    return len(entries)


NEWS_DAYS = 7
NEWS_MAX_PER_RUN = 40
TIPS_MAX_PER_RUN = 30
ADOPT_SCORE = 80  # tracker item vs a news-found row: same glitch if titles this similar
NEWS_NOTE = ("Spotted in a news report and not yet re-tested by the tracker. "
             "Open the source for the exact method, and save first.")


def adoptable_news_row(title: str, index: dict[str, dict[str, Any]]) -> str | None:
    """A glitch we first saw in the news that the tracker has now listed:
    return its slug so the tracker takes it over instead of adding a duplicate."""
    from rapidfuzz import fuzz

    best, best_slug = 0.0, None
    for slug, r in index.items():
        if r.get("origin") != "news" or r.get("source_key"):
            continue
        score = fuzz.token_set_ratio(title.lower(), (r.get("title") or "").lower())
        if score > best:
            best, best_slug = score, slug
    return best_slug if best >= ADOPT_SCORE else None


def news_row(c: dict[str, Any], v: Any, slug: str, today: str, now_iso: str) -> dict[str, Any]:
    """A glitch only known from a headline: no invented steps, link out instead."""
    return {
        **CURATED_DEFAULTS,
        "slug": slug,
        "kind": "glitch",
        "category": "other",
        "title": v.name or c["title"],
        "summary": v.summary,
        "status": "reported",
        "status_note": NEWS_NOTE,
        "confidence": "single",
        "sources": [{"url": c["url"], "site": discovery.source_site(c["url"]), "title": c["title"]}],
        "origin": "news",
        "raw_text": None,
        "first_listed": today,
        "enriched_at": now_iso,  # nothing for the AI to expand on
    }


def tip_row(c: dict[str, Any], v: Any, slug: str, today: str) -> dict[str, Any]:
    return {
        **CURATED_DEFAULTS,
        "slug": slug,
        "kind": "trick",
        "category": "other",
        "title": v.name or c["title"],
        "status": "works",
        "confidence": "several" if "several sources" in c["text"].lower() else "single",
        "sources": [{"url": c["url"], "site": "leonihub.com", "title": f"LeoniHub tips: {c['title']}"}],
        "origin": "tracker",
        "raw_text": c["text"],
        "first_listed": today,
        "enriched_at": None,  # AI write-up from the tips text
    }


def _discover(client, job_thing: str, cands: list[dict[str, Any]], pool: list[dict[str, Any]],
              make_row, now: datetime, slug_prefix: str = "") -> dict[str, Any]:
    """Shared triage: match -> add source, new -> make_row, else reject."""
    stats: dict[str, Any] = {"listed": len(cands), "added": 0, "merged": 0, "rejected": 0, "calls": 0}
    seen = db.get_seen_keys(client, "glitches")
    todo = [c for c in cands if c["key"] not in seen]
    if not todo:
        return stats
    by_slug = {r["slug"]: r for r in pool}
    existing = [(r["slug"], dedupe.label(r)) for r in pool]
    verdicts, stats["calls"], err = discovery.triage_all(job_thing, todo, existing, dedupe.triage, dedupe.nearest)
    if err:
        stats["ai"] = err
    index = db.get_glitch_index(client)
    today, now_iso = now.date().isoformat(), now.isoformat()
    seen_rows, new_rows = [], []
    for c in todo:
        v = verdicts.get(c["key"])
        if v is None:
            continue
        src = {"url": c["url"], "site": discovery.source_site(c["url"]), "title": c["title"]}
        if v.match and v.match in by_slug:
            merged = merge_sources(index.get(v.match, {}).get("sources") or [], [src])
            db.update_glitch(client, v.match, {"sources": merged})
            stats["merged"] += 1
            seen_rows.append({"key": c["key"], "job": "glitches", "decision": "merged", "target_slug": v.match, "title": c["title"]})
        elif v.on_topic:
            slug = f"{slug_prefix}{slugify(v.name or c['title'])}"[:90]
            while slug in index:
                slug = f"{slug}-2"[:90]
            row = make_row(c, v, slug, today, now_iso)
            new_rows.append(row)
            index[slug] = row
            stats["added"] += 1
            seen_rows.append({"key": c["key"], "job": "glitches", "decision": "added", "target_slug": slug, "title": c["title"]})
        else:
            stats["rejected"] += 1
            seen_rows.append({"key": c["key"], "job": "glitches", "decision": "rejected", "title": c["title"]})
    if new_rows:
        db.upsert_glitches(client, new_rows)
    db.mark_seen(client, seen_rows)
    return stats


def discover_tips(client, http: httpx.Client, now: datetime, use_ai: bool) -> dict[str, Any]:
    resp = http.get(discovery.TIPS_URL, timeout=30)
    resp.raise_for_status()
    cands = discovery.parse_tips(resp.text)
    if not cands or not use_ai:
        return {"listed": len(cands)}
    pool = [r for r in db.get_titles(client, "glitches", "slug,title,summary,kind") if r["kind"] == "trick"]
    return _discover(client, "gameplay trick or tip", cands[:TIPS_MAX_PER_RUN], pool,
                     lambda c, v, slug, today, _now: tip_row(c, v, slug, today), now, slug_prefix="trick-")


def discover_news(client, now: datetime, use_ai: bool) -> dict[str, Any]:
    cands = discovery.glitch_headlines(db.get_recent_articles(client, NEWS_DAYS))[:NEWS_MAX_PER_RUN]
    if not cands or not use_ai:
        return {"listed": len(cands)}
    pool = [r for r in db.get_titles(client, "glitches", "slug,title,summary,kind") if r["kind"] in ("glitch", "bug", "fake")]
    return _discover(client, "glitch, exploit or bug (one specific one, not a list)", cands, pool, news_row, now)


def sync_tracker(client, http: httpx.Client, now: datetime) -> tuple[int, int, int]:
    """Returns (status_changes, new_entries, items_listed)."""
    resp = http.get(TRACKER_URL, timeout=30)
    resp.raise_for_status()
    items = parse_tracker(resp.text)
    if not items:
        raise RuntimeError("tracker page parsed to 0 items (layout changed?)")
    index = db.get_glitch_index(client)
    by_key = {r["source_key"]: r for r in index.values() if r.get("source_key")}
    changes = added = 0
    new_rows = []
    for item in items:
        row = by_key.get(item["key"])
        if row:
            fields = tracker_update(item, row, now.isoformat())
            if "status" in fields:
                changes += 1
            db.update_glitch(client, row["slug"], fields)
        else:
            r = new_tracker_row(item, now.date().isoformat())
            adopt = adoptable_news_row(item["title"], index)
            if adopt:
                # first seen in the news; the tracker now owns it (status + write-up)
                r.pop("slug")
                r["sources"] = merge_sources(index[adopt].get("sources") or [], r["sources"])
                r.pop("first_listed", None)
                db.update_glitch(client, adopt, r)
                index[adopt]["source_key"] = item["key"]
                changes += 1
                continue
            if r["slug"] in index:  # same title, different key
                r["slug"] = f"{r['slug']}-{item['key']}"[:90]
            new_rows.append(r)
    if new_rows:
        db.upsert_glitches(client, new_rows)
        added = len(new_rows)
    return changes, added, len(items)


def enrich_backlog(client) -> tuple[int, int, str | None]:
    todo = db.get_unenriched_glitches(client, GLITCHES_ENRICH_PER_RUN)
    if not todo:
        return 0, 0, None
    items = [{"key": r["slug"], "raw_text": r["raw_text"] or ""} for r in todo]
    try:
        out, model, calls = enrich_glitches(items)
    except Exception as exc:  # noqa: BLE001
        return 0, 1, f"{type(exc).__name__}: {exc}"[:400]
    now = datetime.now(timezone.utc).isoformat()
    for slug, e in out.items():
        db.update_glitch(
            client,
            slug,
            {
                "summary": e.summary,
                "effect": e.effect,
                "steps": e.steps,
                "warning": e.warning,
                "category": e.category,
                "requirements": e.requirements.model_dump(),
                "enriched_at": now,
            },
        )
    print(f"glitches: enriched {len(out)} via {model}")
    return len(out), calls, None


def run(force: bool = False, use_ai: bool = True) -> int:
    client = db.get_client()
    now = datetime.now(timezone.utc)
    try:
        db.get_glitch_index(client)
    except Exception as exc:  # noqa: BLE001
        if "glitches" in str(exc):
            print(MIGRATION_HINT)
            return 0
        raise

    if not should_sync(db.get_last_run(client, "glitches"), now, force):
        print("glitches: skip (checked recently)")
        return 0

    run_id = db.start_run(client, "glitches")
    errors: dict[str, Any] = {}
    curated = apply_curated(client)
    changes = added = enriched = calls = 0
    problems: list[str] = []
    counts: dict[str, int] = {}
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as http:
        try:
            changes, added, counts["LeoniHub glitch tracker"] = sync_tracker(client, http, now)
        except Exception as exc:  # noqa: BLE001
            errors["tracker"] = f"{type(exc).__name__}: {exc}"[:400]
            problems.append(f"LeoniHub glitch tracker: check failed ({errors['tracker'][:160]})")
        try:
            time.sleep(1)
            tips = discover_tips(client, http, now, use_ai)
            counts["LeoniHub tips page"] = tips["listed"]
            calls += tips.pop("calls", 0)
            added += tips.get("added", 0)
            errors["tips"] = tips
        except Exception as exc:  # noqa: BLE001
            errors["tips_error"] = f"{type(exc).__name__}: {exc}"[:400]
            problems.append(f"LeoniHub tips page: check failed ({errors['tips_error'][:160]})")
    try:
        news = discover_news(client, now, use_ai)
        calls += news.pop("calls", 0)
        added += news.get("added", 0)
        errors["news"] = news
    except Exception as exc:  # noqa: BLE001
        errors["news_error"] = f"{type(exc).__name__}: {exc}"[:400]
    problems += health.check_counts(counts, health.previous_counts(client, "glitches"))
    errors["counts"] = counts
    if use_ai:
        enriched, n, ai_err = enrich_backlog(client)
        calls += n
        if ai_err:
            errors["ai"] = ai_err
    errors["status_changes"] = changes

    print(f"glitches: curated {curated}, status changes {changes}, new {added}, enriched {enriched}, "
          f"tips {errors.get('tips')}, news {errors.get('news')}")
    db.finish_run(client, run_id, new_articles=added, new_stories=enriched,
                  ai_calls=calls, errors=errors)
    if problems:
        health.report(client, "Glitches", problems)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync GTA 6 glitches & tricks")
    ap.add_argument("--force", action="store_true", help="check the tracker now")
    ap.add_argument("--no-ai", action="store_true", help="skip AI write-ups")
    args = ap.parse_args()
    try:
        return run(force=args.force, use_ai=not args.no_ai)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
