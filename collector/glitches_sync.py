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

import db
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


def sync_tracker(client, http: httpx.Client, now: datetime) -> tuple[int, int]:
    """Returns (status_changes, new_entries)."""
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
            if r["slug"] in index:  # same title, different key
                r["slug"] = f"{r['slug']}-{item['key']}"[:90]
            new_rows.append(r)
    if new_rows:
        db.upsert_glitches(client, new_rows)
        added = len(new_rows)
    return changes, added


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
    try:
        with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as http:
            changes, added = sync_tracker(client, http, now)
    except Exception as exc:  # noqa: BLE001
        errors["tracker"] = f"{type(exc).__name__}: {exc}"[:400]
    if use_ai:
        enriched, calls, ai_err = enrich_backlog(client)
        if ai_err:
            errors["ai"] = ai_err
    errors["status_changes"] = changes

    print(f"glitches: curated {curated}, status changes {changes}, new {added}, enriched {enriched}")
    db.finish_run(client, run_id, new_articles=added, new_stories=enriched,
                  ai_calls=calls, errors=errors)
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
