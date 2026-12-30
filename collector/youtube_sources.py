"""YouTube as a source for the Glitches (glitches + tricks) and Secrets tabs.

Topics (each gated on its own, all riding the 10-min collect trigger):
  glitch  (every 12 h) single-glitch videos. Comments are read to judge whether
          it still works; Gemini watches the best video per glitch for the
          exact location + timestamped steps. New glitches -> origin=youtube.
  secret  (daily) easter-egg / secret / paranormal videos, usually compilations:
          Gemini lists every item with its own timestamp + location; each item
          is matched to one of our secrets (or added). Targeted searches find a
          video for secrets we have no location for.
  trick   (daily) tips & tricks videos, same compilation flow -> tricks.

Video-level facts go to `yt_videos`, "this video shows entry X at 4:32" to
`video_links`. Comment text is never stored (counts only); stored videos are
refreshed every run and removed when they disappear from YouTube.

    python collector/youtube_sources.py                    # whatever is due
    python collector/youtube_sources.py --force [--topic secret]
    python collector/youtube_sources.py --probe VIDEO_ID [--topic glitch|secret|trick]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

import db
import discovery
import health
import youtube_api as yt
from ai import dedupe
from ai.videos import CommentReport, classify_comments, watch_compilation, watch_video
from config import USER_AGENT, YOUTUBE_API_KEY
from glitches_sync import CURATED_DEFAULTS, merge_sources, slugify

MIGRATION_HINT = "yt_videos/video_links missing: run supabase/migrations/0007_youtube_sources.sql"
LOOKBACK_DAYS = 21
MIN_VIEWS = 2000
MAX_DURATION_S = 90 * 60
TRIAGE_PER_RUN = 30
COMMENT_CHECKS_PER_RUN = 20
COMMENTS_BUDGET_S = 5 * 60   # leave the rest of the run for watching videos
RECHECK_HOURS = 20
RECHECK_MAX_AGE_DAYS = 60
TIME_BUDGET_S = 11 * 60      # per topic: stop starting new Gemini watches after this
RETENTION_DAYS = 30

GTA6 = re.compile(r"\b(gta ?6|gta ?vi|grand theft auto (6|vi))\b|#gta6|#gtavi", re.I)
OTHER_GAME = re.compile(r"\b(gta ?(5|v|iv|4|online)|san andreas)\b", re.I)
SELLER = re.compile(
    r"custom (story ?mode )?save|modded (account|save)|money drop|cash drop|recovery service|"
    r"buy (gta ?6? )?(cash|money)|(cash|money) (for sale|shop|store)|code \w+ for|% ?off\b",
    re.I,
)


@dataclass(frozen=True)
class Topic:
    key: str
    job: str
    gate_hours: int
    queries: tuple[str, ...]
    words: re.Pattern
    watches: int
    targeted: int


TOPICS = {
    "glitch": Topic(
        "glitch", "yt_glitch", 12,
        ("GTA 6 glitch", "GTA 6 money glitch", "GTA 6 glitch after patch", "GTA 6 god mode glitch",
         "GTA 6 car glitch", "GTA 6 out of map glitch", "GTA 6 outfit glitch"),
        re.compile(r"glitch|exploit|\bdupe\b|duplicat|god ?mode|infinite|unlimited|out of (the )?map|"
                   r"under the map|\bclip|\bbug\b", re.I),
        watches=6, targeted=4,
    ),
    "secret": Topic(
        "secret", "yt_secret", 24,
        ("GTA 6 easter eggs", "GTA 6 secret locations", "GTA 6 hidden secrets", "GTA 6 paranormal",
         "GTA 6 ghost location", "GTA 6 UFO location"),
        re.compile(r"easter egg|secret|hidden|myster|ghost|ufo|alien|paranormal|bigfoot|skunk ape|creepy|"
                   r"scary|haunted|cryptid|location|you missed|reference", re.I),
        watches=4, targeted=3,
    ),
    "trick": Topic(
        "trick", "yt_trick", 24,
        ("GTA 6 tips and tricks", "GTA 6 tips you didn't know", "GTA 6 hidden mechanics",
         "GTA 6 things I wish I knew"),
        re.compile(r"\btips?\b|trick|mechanic|wish i knew|didn'?t know|secret|hidden|guide|how to", re.I),
        watches=2, targeted=0,
    ),
}

GLITCH_TRIAGE = (
    "video that demonstrates ONE specific GTA 6 story-mode glitch or exploit, including outfit/clothing "
    "glitches (a video showing two or three methods of the same glitch is fine; NOT news, tips lists, "
    "top-10 compilations, GTA Online/GTA 5 or mod menus)"
)
# Watching settles it: the AI then sees what the video shows, not just its title.
WATCHED_THING = "GTA 6 story-mode glitch or exploit (outfit/clothing glitches included)"
# Titles that are probably ONE glitch even though they don't say which.
MAYBE_GLITCH = re.compile(r"glitch|exploit|god ?mode|infinite money|unlimited money|\bdupe\b|duplicat", re.I)
NOT_ONE_GLITCH = re.compile(
    r"\b(?<!gta )(?<!gta)\d+\s*\+?\s*(glitches|tips|things|facts|secrets|details|ways)\b|glitches (that|you)|facts|funny|fails|"
    r"tested|compilation|\btop \d+|react|review|perfectly balanced|cheap|\bgta ?(5|v)\b|#gta5", re.I)
# Reasons another topic may still want the video for.
OTHER_TOPIC_REASONS = {"not a glitch video", "not a secret video", "not a trick video", "glitch video"}

ITEM_THING = {
    "secret": ("GTA 6 easter egg, secret, hidden location/item or paranormal event (NOT gameplay experiments "
               "like 'can the police find me', sniper/hiding spots, challenges, tips or glitches)"),
    "trick": "GTA 6 gameplay tip or trick",
}

VERDICT_RANK = {"works": 4, "mixed": 2, "unknown": 1, "fails": 0, "patched": 0, "fake": -1}
STATUS_FROM_VERDICT = {"works": "works", "patched": "patched", "fake": "fake"}
NOTE_FROM_VERDICT = {
    "works": "Recent YouTube comments say this works.",
    "mixed": "YouTube comments are split: it works for some players, not for others.",
    "fails": "Most recent YouTube comments say this doesn't work (any more).",
    "patched": "YouTube comments say Rockstar patched this.",
    "fake": "YouTube commenters call this fake or clickbait.",
    "unknown": "Found on YouTube; not enough comments yet to tell if it works.",
}


# ---------------------------------------------------------------------------
# pure helpers (tested)
# ---------------------------------------------------------------------------
def prefilter(d: dict[str, Any], topic: Topic) -> str | None:
    """Reject reason, 'LOW_VIEWS' (skip for now, may grow) or None (keep)."""
    title = d.get("title") or ""
    text = f"{title} {(d.get('description') or '')[:600]}"
    if not GTA6.search(text):
        return "not GTA 6"
    if OTHER_GAME.search(title) and not GTA6.search(title):
        return "another GTA game"
    if not topic.words.search(title):
        return f"not a {topic.key} video"
    if topic.key != "glitch" and re.search(r"glitch|exploit|\bdupe\b", title, re.I):
        return "glitch video"  # the glitch topic handles those
    lang = (d.get("language") or "").lower()
    if lang and not lang.startswith("en"):
        return "not English"
    limit = 40 * 60 if topic.key == "glitch" else MAX_DURATION_S
    if d.get("duration_s") and d["duration_s"] > limit:
        return "too long"
    if (d.get("views") or 0) < MIN_VIEWS:
        return "LOW_VIEWS"
    return None


def guess_category(title: str) -> str:
    t = title.lower()
    for cat, pat in (
        ("outfit", r"outfit|cloth|topless|bottomless|naked|nude|shirt|hat|mask|costume"),
        ("money", r"money|cash|\$|million|dupe|duplicat|stash"),
        ("invincibility", r"god ?mode|invincib|invisible"),
        ("vehicles", r"\bcars?\b|vehicle|boat|bike|tank|plane|heli"),
        ("weapons", r"\bguns?\b|weapon|ammo"),
        ("access", r"out of (the )?map|under the map|\bclip|inside|locked|interior|wall"),
        ("relationship", r"relationship|partner"),
    ):
        if re.search(pat, t):
            return cat
    return "other"


def comment_counts(comments: list[dict[str, Any]], report: CommentReport) -> tuple[dict[str, Any], int]:
    """Labels -> counts (last 7 days / all read). Creator comments and bot-like
    praise never count. Returns (counts, fake_reports)."""
    c: dict[str, Any] = {k: 0 for k in ("works_7d", "fails_7d", "patched_7d", "works_total", "fails_total", "patched_total")}
    last: dict[str, str | None] = {"works": None, "fails": None}
    fake = 0
    bucket = {"works": "works", "partial": "works", "fails": "fails", "fake": "fails", "patched": "patched"}
    for lb in report.labels:
        com = comments[lb.i]
        if com.get("by_creator") or lb.label not in bucket:
            continue
        b = bucket[lb.label]
        fake += lb.label == "fake"
        c[f"{b}_total"] += 1
        if com.get("age_days") is not None and com["age_days"] <= 7:
            c[f"{b}_7d"] += 1
        key = "works" if b == "works" else "fails"
        ts = com.get("published_at")
        if ts and (last[key] is None or ts > last[key]):
            last[key] = ts
    c["last_works_at"], c["last_fails_at"] = last["works"], last["fails"]
    return c, fake


def comment_verdict(c: dict[str, Any], fake: int = 0) -> str:
    w, f, p = c["works_7d"], c["fails_7d"], c["patched_7d"]
    if w + f + p < 3:  # quiet week: fall back to everything we read
        w, f, p = c["works_total"], c["fails_total"], c["patched_total"]
    if w + f + p < 3:
        return "unknown"
    if p >= 2 and p >= w:
        return "patched"
    if fake >= 3 and w < fake:
        return "fake"
    if w >= 2 * (f + p):
        return "works"
    if f + p >= 2 * max(w, 1):
        return "fails"
    return "mixed"


def scam_check(description: str, creator_comments: list[str], ai_flag: bool) -> tuple[bool, str | None]:
    if SELLER.search(" ".join([description or "", *creator_comments])) or ai_flag:
        return True, "The creator advertises selling GTA 6 cash, saves or accounts. Never buy these or log in anywhere for a glitch."
    return False, None


def entry_score(e: dict[str, Any]) -> float:
    """e = {"video": yt_videos row, "link": video_links row}."""
    v, link = e["video"], e["link"]
    s = VERDICT_RANK.get(v.get("verdict") or "unknown", 1) * 10 + math.log10((v.get("views") or 0) + 10)
    if link.get("place"):
        s += 4 + (2 if link.get("location_confidence") == "high" else 0)
    if v.get("scam_risk"):
        s -= 3
    return s


def best_entry(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    live = [e for e in entries if e["video"].get("status") == "active"]
    return max(live, key=entry_score) if live else None


def _sources(entries: list[dict[str, Any]]) -> list[dict[str, str]]:
    out = []
    for e in sorted(entries, key=entry_score, reverse=True)[:5]:
        v, link = e["video"], e["link"]
        t = f"&t={link['start_s']}s" if link.get("start_s") else ""
        out.append({"url": f"https://www.youtube.com/watch?v={v['video_id']}{t}",
                    "site": f"YouTube: {v.get('channel') or 'video'}", "title": v["title"]})
    return out


def _located(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    loc = [e for e in entries if e["link"].get("place")]
    return max(loc, key=lambda e: (e["link"].get("location_confidence") == "high", entry_score(e)))["link"] if loc else None


def glitch_update(glitch: dict[str, Any], entries: list[dict[str, Any]], now_iso: str) -> dict[str, Any]:
    """Fields to change on a glitch/trick given its live video entries."""
    entries = [e for e in entries if e["video"].get("status") == "active"]
    best = best_entry(entries)
    if not best:
        return {}
    f: dict[str, Any] = {}
    if glitch.get("video_id") != best["video"]["video_id"]:
        f["video_id"] = best["video"]["video_id"]
    from_video = glitch.get("origin") in ("youtube", "news")
    loc = _located(entries)
    if loc:
        if not glitch.get("place") or from_video:
            f["place"] = loc["place"]
        if loc.get("region") and (not glitch.get("region") or from_video):
            f["region"] = loc["region"]
        if loc.get("location_how") and (not glitch.get("location_how") or from_video):
            f["location_how"] = loc["location_how"]
    stepped = [e for e in entries if e["link"].get("steps")]
    if stepped:
        link = max(stepped, key=entry_score)["link"]
        if from_video or not glitch.get("steps"):
            f["steps"] = [st["text"] for st in link["steps"]]
        if link.get("summary") and (from_video or not glitch.get("summary")):
            f["summary"] = link["summary"]
        analysis = (max(stepped, key=entry_score)["video"].get("analysis") or {})
        if analysis.get("effect") and (from_video or not glitch.get("effect")):
            f["effect"] = analysis["effect"]
        if analysis.get("warning") and not glitch.get("warning"):
            f["warning"] = analysis["warning"]
        req = analysis.get("requirements") or {}
        if any(req.values()) and (from_video or not any((glitch.get("requirements") or {}).values())):
            f["requirements"] = req
        if not glitch.get("enriched_at"):
            f["enriched_at"] = now_iso
    if glitch.get("origin") == "youtube" and glitch.get("kind") == "glitch":
        verdict = best["video"].get("verdict") or "unknown"
        status = STATUS_FROM_VERDICT.get(verdict, "reported")
        if status != glitch.get("status"):
            f["status"] = status
            f["status_changed_at"] = now_iso
        f["status_note"] = best["video"].get("comments_summary") or NOTE_FROM_VERDICT[verdict]
        f["confidence"] = "several" if len(entries) >= 2 else "single"
    merged = merge_sources(glitch.get("sources") or [], _sources(entries))
    if len(merged) != len(glitch.get("sources") or []):
        f["sources"] = merged
    return f


def secret_update(secret: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Secrets keep their own write-up; YouTube adds the video, and the spot
    when we didn't know it."""
    entries = [e for e in entries if e["video"].get("status") == "active"]
    best = best_entry(entries)
    if not best:
        return {}
    f: dict[str, Any] = {}
    if secret.get("video_id") != best["video"]["video_id"]:
        f["video_id"] = best["video"]["video_id"]
    loc = _located(entries)
    from_video = secret.get("origin") == "youtube"
    if loc and (from_video or loc.get("location_confidence") == "high"):  # vague guesses don't fill our rows
        if not secret.get("place") or from_video:
            f["place"] = loc["place"]
        if loc.get("region") and (not secret.get("region") or secret.get("region") == "unknown"
                                  or secret.get("region_inferred") or from_video):
            f["region"] = loc["region"]
            f["region_inferred"] = False
        if loc.get("location_how") and (not secret.get("where_text") or from_video):
            f["where_text"] = loc["location_how"]
    merged = merge_sources(secret.get("sources") or [], _sources(entries))
    if len(merged) != len(secret.get("sources") or []):
        f["sources"] = merged
        f["confirmed_count"] = max(int(secret.get("confirmed_count") or 1),
                                   len({s.get("site") for s in merged}))
        if f["confirmed_count"] >= 2 and secret.get("verification", "single_source") == "single_source":
            f["verification"] = "confirmed"  # disputed / rumour stay as they are
    return f


def link_row(video_id: str, item: Any, *, glitch_slug: str | None = None, secret_slug: str | None = None) -> dict[str, Any]:
    return {
        "video_id": video_id,
        "glitch_slug": glitch_slug,
        "secret_slug": secret_slug,
        "start_s": item.start_s if hasattr(item, "start_s") else 0,
        "name": item.name,
        "summary": item.summary,
        "place": item.place,
        "region": item.region,
        "location_how": item.location_how,
        "location_at_s": item.location_at_s,
        "location_confidence": item.location_confidence,
        "steps": [s.model_dump() for s in item.steps],
    }


def new_glitch_row(name: str, summary: str | None, video: dict[str, Any], slug: str, today: str,
                   kind: str = "glitch") -> dict[str, Any]:
    return {
        **CURATED_DEFAULTS,
        "slug": slug,
        "kind": kind,
        "category": guess_category(f"{name} {video['title']}") if kind == "glitch" else "other",
        "title": name[:90],
        "summary": summary,
        "status": "reported" if kind == "glitch" else "works",
        "status_note": NOTE_FROM_VERDICT["unknown"] if kind == "glitch" else None,
        "confidence": "single",
        "sources": [{"url": f"https://www.youtube.com/watch?v={video['video_id']}",
                     "site": f"YouTube: {video.get('channel') or 'video'}", "title": video["title"]}],
        "origin": "youtube",
        "raw_text": None,
        "first_listed": today,
        "enriched_at": None,  # set once Gemini has watched the video
        "video_id": video["video_id"],
    }


def new_secret_row(item: Any, video: dict[str, Any], slug: str, today: str, now_iso: str) -> dict[str, Any]:
    steps = [s.text for s in item.steps]
    return {
        "slug": slug,
        "title": item.name[:120],
        "category": "paranormal" if item.is_paranormal else "secret",
        "is_paranormal": bool(item.is_paranormal),
        "summary": item.summary,
        "steps": steps,
        "requirements": item.requirements.model_dump(),
        "region": item.region,
        "place": item.place,
        "where_text": item.location_how,
        "sources": [{"url": f"https://www.youtube.com/watch?v={video['video_id']}&t={item.start_s or 0}s",
                     "site": f"YouTube: {video.get('channel') or 'video'}", "title": video["title"]}],
        "confirmed_count": 1,
        "verification": "single_source",
        "raw_what": item.summary,
        "raw_where": item.location_how,
        "raw_how": " ".join(steps),
        "origin": "youtube",
        "source_url": f"https://www.youtube.com/watch?v={video['video_id']}",
        "first_listed": today,
        "enriched_at": now_iso,  # written from the video already
        "video_id": video["video_id"],
    }


def video_row(d: dict[str, Any], topic: str, **extra: Any) -> dict[str, Any]:
    return {
        "video_id": d["video_id"],
        "topic": topic,
        "title": d["title"][:300],
        "channel": d.get("channel"),
        "channel_id": d.get("channel_id"),
        "published_at": d.get("published_at"),
        "duration_s": d.get("duration_s"),
        "views": d.get("views"),
        "likes": d.get("likes"),
        "comment_count": d.get("comment_count"),
        "thumbnail_url": d.get("thumbnail_url"),
        "raw_description": (d.get("description") or "")[:2000],
        "status": "active",
        "reject_reason": None,
        "proposed_name": None,
        **extra,
    }


# ---------------------------------------------------------------------------
# DB
# ---------------------------------------------------------------------------
def _all(client, table: str) -> list[dict[str, Any]]:
    out, start = [], 0
    while True:
        rows = client.table(table).select("*").range(start, start + 999).execute().data or []
        out += rows
        if len(rows) < 1000:
            return out
        start += 1000


class Store:
    """Everything the run needs, loaded once."""

    def __init__(self, client):
        self.client = client
        self.videos = {r["video_id"]: r for r in _all(client, "yt_videos")}
        self.links = _all(client, "video_links")
        self.glitches = {g["slug"]: g for g in db.get_titles(
            client, "glitches",
            "slug,title,summary,kind,status,origin,place,region,location_how,steps,effect,warning,requirements,"
            "sources,video_id,enriched_at,user_status")}
        self.secrets = {s["slug"]: s for s in db.get_titles(
            client, "secrets",
            "slug,title,summary,origin,place,region,region_inferred,where_text,sources,confirmed_count,verification,video_id,"
            "is_paranormal,user_status")}

    def save_videos(self, rows: list[dict[str, Any]]) -> None:
        for i in range(0, len(rows), 100):
            self.client.table("yt_videos").upsert(rows[i : i + 100], on_conflict="video_id").execute()
        for r in rows:
            self.videos[r["video_id"]] = {**self.videos.get(r["video_id"], {}), **r}

    def update_video(self, vid: str, fields: dict[str, Any]) -> None:
        self.client.table("yt_videos").update(fields).eq("video_id", vid).execute()
        self.videos.setdefault(vid, {}).update(fields)

    def save_link(self, row: dict[str, Any]) -> None:
        col = "glitch_slug" if row.get("glitch_slug") else "secret_slug"
        existing = next((l for l in self.links if l["video_id"] == row["video_id"] and l.get(col) == row[col]), None)
        if existing:
            self.client.table("video_links").update(row).eq("id", existing["id"]).execute()
            existing.update(row)
        else:
            data = self.client.table("video_links").insert(row).execute().data
            self.links.append(data[0] if data else row)

    def entries(self, col: str) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        for link in self.links:
            slug, v = link.get(col), self.videos.get(link["video_id"])
            if slug and v:
                out.setdefault(slug, []).append({"video": v, "link": link})
        return out


# ---------------------------------------------------------------------------
# stages
# ---------------------------------------------------------------------------
def refresh_stored(store: Store, http, now_iso: str) -> int:
    ids = [vid for vid, r in store.videos.items() if r.get("status") == "active"]
    if not ids:
        return 0
    details, units = yt.fetch_video_details(http, YOUTUBE_API_KEY, ids)
    seen = set()
    for d in details:
        seen.add(d["video_id"])
        store.update_video(d["video_id"], {"views": d["views"], "likes": d["likes"], "comment_count": d["comment_count"],
                                           "thumbnail_url": d["thumbnail_url"], "updated_at": now_iso})
    for vid in set(ids) - seen:  # deleted / private on YouTube: drop it (links cascade)
        store.client.table("yt_videos").delete().eq("video_id", vid).execute()
        store.videos.pop(vid, None)
        store.links = [l for l in store.links if l["video_id"] != vid]
    return units


def search_candidates(store: Store, http, topic: Topic, now: datetime, stats: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Search + filter. Rejected videos are stored (so they're not re-checked);
    returns details of the ones to keep, most-viewed first."""
    units = 0
    after = (now - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found: list[str] = []
    for q in topic.queries:
        ids, u = yt.search_ids(http, YOUTUBE_API_KEY, q, after, max_results=50)
        found += ids
        units += u
    stats["search_found"] = len(set(found))
    old = (now - timedelta(days=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for q in targeted_queries(store, topic):
        ids, u = yt.search_ids(http, YOUTUBE_API_KEY, q, old, max_results=5, order="relevance")
        found += ids
        units += u
    new_ids = [i for i in dict.fromkeys(found) if i not in store.videos]
    details, u = yt.fetch_video_details(http, YOUTUBE_API_KEY, new_ids) if new_ids else ([], 0)
    units += u
    # videos another topic's search turned down ("How to launch your car" from a
    # glitch search) get a second look here, at no quota cost
    details += [stored_details(r) for r in store.videos.values()
                if r.get("status") == "rejected" and r.get("topic") != topic.key
                and r.get("reject_reason") in OTHER_TOPIC_REASONS and (r.get("created_at") or "9") >= after]
    keep, rejected = [], []
    for d in details:
        reason = prefilter(d, topic)
        if reason == "LOW_VIEWS":
            continue
        if reason:
            if d.get("_stored"):
                continue  # already rejected by its own topic
            rejected.append(video_row(d, topic.key, status="rejected", reject_reason=reason))
        else:
            keep.append(d)
    store.save_videos(rejected)
    stats["rejected"] = len(rejected)
    keep.sort(key=lambda d: d.get("views") or 0, reverse=True)
    return keep, units


def stored_details(r: dict[str, Any]) -> dict[str, Any]:
    """A stored yt_videos row back in the shape fetch_video_details returns."""
    return {"video_id": r["video_id"], "title": r["title"], "description": r.get("raw_description") or "",
            "channel": r.get("channel"), "channel_id": r.get("channel_id"), "published_at": r.get("published_at"),
            "language": None, "duration_s": r.get("duration_s"), "views": r.get("views"), "likes": r.get("likes"),
            "comment_count": r.get("comment_count"), "thumbnail_url": r.get("thumbnail_url"), "_stored": True}


def targeted_queries(store: Store, topic: Topic) -> list[str]:
    if topic.key == "glitch":
        todo = [g for g in store.glitches.values() if g["kind"] == "glitch" and g["status"] in ("works", "reported")
                and not g.get("video_id")]
        return [f"GTA 6 {g['title']} glitch" for g in todo[: topic.targeted]]
    if topic.key == "secret":
        todo = [s for s in store.secrets.values() if not s.get("video_id") and not s.get("place")]
        todo.sort(key=lambda s: (not s.get("is_paranormal"), -(s.get("confirmed_count") or 1)))
        return [f"GTA 6 {s['title']} location" for s in todo[: topic.targeted]]
    return []


def discover_glitches(store: Store, http, now: datetime, stats: dict[str, Any]) -> int:
    topic = TOPICS["glitch"]
    keep, units = search_candidates(store, http, topic, now, stats)
    keep = keep[:TRIAGE_PER_RUN]
    if not keep:
        return units
    pool = [(g["slug"], dedupe.label(g)) for g in store.glitches.values() if g["kind"] in ("glitch", "bug", "fake")]
    cands = [{"key": d["video_id"], "title": d["title"], "text": (d.get("description") or "")[:800]} for d in keep]
    verdicts, calls, err = discovery.triage_all(GLITCH_TRIAGE, cands, pool, dedupe.triage, dedupe.nearest)
    stats["ai_calls"] += calls
    if err:
        stats["triage_error"] = err
    from rapidfuzz import fuzz

    today = now.date().isoformat()
    made: list[tuple[str, str]] = []
    videos, new_rows, links = [], [], []
    for d in keep:
        v = verdicts.get(d["video_id"])
        if v is None:
            continue
        if not v.on_topic:
            if MAYBE_GLITCH.search(d["title"]) and not NOT_ONE_GLITCH.search(d["title"]):
                videos.append(video_row(d, "glitch"))  # vague title: watching will tell which glitch
                stats["to_identify"] = stats.get("to_identify", 0) + 1
            else:
                videos.append(video_row(d, "glitch", status="rejected", reject_reason="not a single-glitch demo"))
            continue
        slug = v.match if v.match in store.glitches else None
        name = v.name or d["title"]
        if slug is None:
            slug = next((s for n, s in made if fuzz.token_set_ratio(n.lower(), name.lower()) >= 85), None)
        if slug is None:
            slug = slugify(name)
            while slug in store.glitches:
                slug = f"{slug}-yt"[:90]
            row = new_glitch_row(name, v.summary, d, slug, today)
            new_rows.append(row)
            store.glitches[slug] = row
            made.append((name, slug))
        videos.append(video_row(d, "glitch", status="active", proposed_name=v.name))
        links.append({"video_id": d["video_id"], "glitch_slug": slug, "secret_slug": None, "start_s": 0, "name": name})
    if new_rows:
        db.upsert_glitches(store.client, new_rows)
    store.save_videos(videos)
    for link in links:
        store.save_link(link)
    stats.update(new_videos=len(links), new_glitches=len(new_rows))
    return units


def check_comments(store: Store, http, video: dict[str, Any], now_iso: str) -> tuple[int, int]:
    newest, u1 = yt.fetch_comments(http, YOUTUBE_API_KEY, video["video_id"], video.get("channel_id"), "time", 100)
    top, u2 = yt.fetch_comments(http, YOUTUBE_API_KEY, video["video_id"], video.get("channel_id"), "relevance", 50)
    seen, comments = set(), []
    for c in newest + top:
        if c["text"] not in seen:
            seen.add(c["text"])
            comments.append(c)
    comments = comments[:130]
    report, calls = classify_comments(video["title"], comments) if comments else (CommentReport(), 0)
    counts, fake = comment_counts(comments, report)
    scam, note = scam_check(video.get("raw_description") or "", [c["text"] for c in comments if c.get("by_creator")],
                            report.creator_sells)
    analysis = dict(video.get("analysis") or {})
    if report.location_clues:
        analysis["clues"] = report.location_clues
    store.update_video(video["video_id"], {
        **counts, "verdict": comment_verdict(counts, fake), "comments_read": len(comments),
        "platform_notes": report.platform_notes, "comments_summary": report.summary,
        "comments_checked_at": now_iso, "scam_risk": scam, "scam_note": note,
        "analysis": analysis or None, "updated_at": now_iso,
    })
    return u1 + u2, calls


def watch_glitch(store: Store, http, video: dict[str, Any], now_iso: str) -> None:
    clues = (video.get("analysis") or {}).get("clues")
    a, model = watch_video(http, video["video_id"], video["title"], video.get("duration_s"), clues)
    if not a.is_glitch_video:
        store.update_video(video["video_id"], {"status": "rejected", "reject_reason": "video doesn't show a glitch",
                                               "analyzed_at": now_iso})
        return
    analysis = {**a.model_dump(), "identified": False, **({"clues": clues} if clues else {})}
    store.update_video(video["video_id"], {"analysis": analysis, "analyzed_at": now_iso, "analysis_model": model,
                                           "updated_at": now_iso})


def identify_watched(store: Store, now: datetime, stats: dict[str, Any]) -> None:
    """Match each watched glitch video again, now from what it SHOWS: confirm
    its glitch, move it to the right one, or create a new glitch."""
    from rapidfuzz import fuzz

    from ai.videos import VideoAnalysis

    todo = [v for v in store.videos.values() if v.get("topic") == "glitch" and v.get("status") == "active"
            and v.get("analyzed_at") and "is_glitch_video" in (v.get("analysis") or {})
            and not v["analysis"].get("identified")]
    if not todo:
        return
    pool = [(g["slug"], dedupe.label(g)) for g in store.glitches.values() if g["kind"] in ("glitch", "bug", "fake")]
    cands = []
    for v in todo:
        a = v["analysis"]
        text = " ".join(x for x in (a.get("summary"), a.get("effect") and f"Effect: {a['effect']}.",
                                    a.get("place") and f"Where: {a['place']}.") if x)
        cands.append({"key": v["video_id"], "title": a.get("name") or v["title"], "text": text})
    verdicts, calls, err = discovery.triage_all(WATCHED_THING, cands, pool, dedupe.triage, dedupe.nearest)
    stats["ai_calls"] += calls
    if err:
        stats["identify_error"] = err
    now_iso, today = now.isoformat(), now.date().isoformat()
    made: list[tuple[str, str]] = []
    moved = created = 0
    for v in todo:
        verdict = verdicts.get(v["video_id"])
        if verdict is None:
            continue  # AI failed: try again next run
        vid, a = v["video_id"], VideoAnalysis.model_validate(v["analysis"])
        current = [l for l in store.links if l["video_id"] == vid and l.get("glitch_slug")]
        cur = current[0]["glitch_slug"] if current else None
        own = cur and (store.glitches.get(cur) or {}).get("origin") == "youtube" and not any(
            l["glitch_slug"] == cur and l["video_id"] != vid for l in store.links)  # glitch made from this video
        if not verdict.on_topic:
            target = cur
        elif verdict.match in store.glitches:
            target = verdict.match
        elif own:
            target = cur
        else:
            name = a.name or verdict.name or v["title"]
            target = next((s for n, s in made if fuzz.token_set_ratio(n.lower(), name.lower()) >= 85), None)
            if target is None:
                target = slugify(name)
                while target in store.glitches:
                    target = f"{target}-yt"[:90]
                row = new_glitch_row(name, a.summary or verdict.summary, v, target, today)
                db.upsert_glitches(store.client, [row])
                store.glitches[target] = row
                made.append((name, target))
                created += 1
        if target is None:
            store.update_video(vid, {"status": "rejected", "reject_reason": "couldn't tell which glitch"})
            continue
        for l in current:
            if l["glitch_slug"] != target:
                store.client.table("video_links").delete().eq("id", l["id"]).execute()
                store.links.remove(l)
                moved += 1
                old = store.glitches.get(l["glitch_slug"]) or {}
                if old and l.get("place") and old.get("place") == l["place"]:
                    # that location came from this video, which shows a different glitch
                    fields = {"place": None, "region": None, "location_how": None}
                    db.update_glitch(store.client, old["slug"], fields)
                    old.update(fields)
        store.save_link({**link_row(vid, a, glitch_slug=target), "start_s": 0, "updated_at": now_iso})
        store.update_video(vid, {"analysis": {**v["analysis"], "identified": True}, "updated_at": now_iso})
    stats.update(identified=len(todo), moved=moved, created_after_watch=created)


def watch_compilation_video(store: Store, http, video: dict[str, Any], topic: Topic, now: datetime,
                            stats: dict[str, Any]) -> None:
    now_iso = now.isoformat()
    comp, model = watch_compilation(http, video["video_id"], video["title"], video.get("duration_s"), topic.key)
    stats["ai_calls"] += 1
    if not comp.relevant or not comp.items:
        store.update_video(video["video_id"], {"status": "rejected", "reject_reason": f"no {topic.key} items found",
                                               "analyzed_at": now_iso})
        return
    store.update_video(video["video_id"], {
        "analysis": {"items": [i.model_dump() for i in comp.items], "linked": False}, "analyzed_at": now_iso,
        "analysis_model": model, "is_compilation": len(comp.items) > 1, "updated_at": now_iso,
    })


def link_items(store: Store, topic: Topic, now: datetime, stats: dict[str, Any]) -> None:
    """Match every item Gemini listed in a watched secret/trick video to one of
    our entries (or add it). Per-item results are kept in the analysis, so a
    failed AI call is simply retried next run."""
    from ai.videos import Item

    now_iso, today = now.isoformat(), now.date().isoformat()
    todo = [v for v in store.videos.values() if v.get("topic") == topic.key and v.get("status") == "active"
            and (v.get("analysis") or {}).get("items") and not v["analysis"].get("linked")]
    if topic.key == "secret":
        pool = [(s["slug"], dedupe.label(s)) for s in store.secrets.values()]
    else:
        pool = [(g["slug"], dedupe.label(g)) for g in store.glitches.values() if g["kind"] == "trick"]
    for video in todo:
        vid, analysis = video["video_id"], dict(video["analysis"])
        raw = [dict(x) for x in analysis["items"]]
        col = "secret_slug" if topic.key == "secret" else "glitch_slug"
        done_by_name = {l.get("name"): l[col] for l in store.links if l["video_id"] == vid and l.get(col)}
        for x in raw:  # rows linked before per-item results were kept
            if "result" not in x and x.get("name") in done_by_name:
                x["result"] = done_by_name[x["name"]]
        open_items = [(n, Item.model_validate(x)) for n, x in enumerate(raw) if "result" not in x]
        for n, it in open_items:
            if not (it.place or it.location_how or it.steps):
                raw[n]["result"] = "skipped: no location or steps"  # useless without where/how
        open_items = [(n, it) for n, it in open_items if "result" not in raw[n]]
        cands = [{"key": f"i{n}", "title": it.name, "text": f"{it.summary or ''} {it.place or ''}"} for n, it in open_items]
        verdicts, calls, err = discovery.triage_all(ITEM_THING[topic.key], cands, pool, dedupe.triage, dedupe.nearest)
        stats["ai_calls"] += calls
        if err:
            stats[f"{topic.key}_triage_error"] = err
        for n, it in open_items:
            v = verdicts.get(f"i{n}")
            if v is None:
                continue  # AI failed for this one: retried next run
            if not v.on_topic:
                raw[n]["result"] = "rejected"
                continue
            if topic.key == "secret":
                slug = v.match if v.match in store.secrets else None
                if slug is None:
                    if not (it.place or it.location_how):
                        raw[n]["result"] = "skipped: new but no location"
                        continue
                    slug = slugify(it.name)[:80]
                    while slug in store.secrets:
                        slug = f"{slug}-yt"
                    row = new_secret_row(it, video, slug, today, now_iso)
                    db.upsert_secrets(store.client, [row])
                    store.secrets[slug] = row
                    pool.append((slug, dedupe.label(row)))
                    stats["new_secrets"] = stats.get("new_secrets", 0) + 1
                store.save_link(link_row(vid, it, secret_slug=slug))
            else:
                slug = v.match if v.match in store.glitches else None
                if slug is None:
                    slug = f"trick-{slugify(it.name)}"[:90]
                    while slug in store.glitches:
                        slug = f"{slug}-yt"[:90]
                    row = new_glitch_row(it.name, it.summary, video, slug, today, kind="trick")
                    row.update(steps=[s.text for s in it.steps], place=it.place, region=it.region,
                               location_how=it.location_how, requirements=it.requirements.model_dump(),
                               enriched_at=now_iso)
                    db.upsert_glitches(store.client, [row])
                    store.glitches[slug] = row
                    pool.append((slug, dedupe.label(row)))
                    stats["new_tricks"] = stats.get("new_tricks", 0) + 1
                store.save_link(link_row(vid, it, glitch_slug=slug))
            raw[n]["result"] = slug
            stats["links"] = stats.get("links", 0) + 1
        analysis.update(items=raw, linked=all("result" in x for x in raw))
        store.update_video(vid, {"analysis": analysis, "updated_at": now_iso})


def update_targets(store: Store, now_iso: str) -> int:
    changed = 0
    by_glitch = store.entries("glitch_slug")
    for slug, g in list(store.glitches.items()):
        # found only on YouTube and its videos are gone: nothing left to show
        if g.get("origin") == "youtube" and slug not in by_glitch and g.get("user_status", "todo") == "todo":
            store.client.table("glitches").delete().eq("slug", slug).execute()
            store.glitches.pop(slug)
            changed += 1
    for slug, g in store.glitches.items():
        if g.get("video_id") and slug not in by_glitch:  # its video moved to another glitch
            db.update_glitch(store.client, slug, {"video_id": None})
            g["video_id"] = None
            changed += 1
    for slug, entries in by_glitch.items():
        g = store.glitches.get(slug)
        if not g:
            continue
        live = [e for e in entries if e["video"].get("status") == "active"]
        if not live and g.get("origin") == "youtube" and g.get("user_status", "todo") == "todo":
            store.client.table("glitches").delete().eq("slug", slug).execute()  # its only video wasn't real
            changed += 1
            continue
        fields = glitch_update(g, entries, now_iso)
        if fields:
            db.update_glitch(store.client, slug, fields)
            changed += 1
    for slug, entries in store.entries("secret_slug").items():
        s = store.secrets.get(slug)
        fields = secret_update(s, entries) if s else {}
        if fields:
            fields["updated_at"] = now_iso
            db.update_secret(store.client, slug, fields)
            changed += 1
    return changed


def housekeeping(client, now: datetime) -> None:
    cutoff = (now - timedelta(days=RETENTION_DAYS)).isoformat()
    client.table("yt_videos").delete().eq("status", "rejected").lt("created_at", cutoff).execute()
    # secret/trick videos never got their turn to be watched: drop, they may be found again
    client.table("yt_videos").delete().in_("topic", ["secret", "trick"]).is_("analyzed_at", "null") \
        .lt("created_at", cutoff).execute()


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
def _due(client, topic: Topic, now: datetime, force: bool) -> bool:
    last = db.get_last_run(client, topic.job)
    return force or last is None or now - last >= timedelta(hours=topic.gate_hours)


def run(force: bool = False, only: str | None = None) -> int:
    client = db.get_client()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    try:
        client.table("video_links").select("id").limit(1).execute()
    except Exception as exc:  # noqa: BLE001
        if "video_links" in str(exc) or "yt_videos" in str(exc):
            print(MIGRATION_HINT)
            return 0
        raise
    if not YOUTUBE_API_KEY:
        print("youtube sources: YOUTUBE_API_KEY not set, skipping")
        return 0
    due = [t for k, t in TOPICS.items() if (only in (None, k)) and _due(client, t, now, force)]
    if not due:
        print("youtube sources: nothing due")
        return 0
    if not force:
        due = due[:1]  # one topic per 10-min trigger keeps each run short

    store = Store(client)
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as http:
        units = refresh_stored(store, http, now_iso)
        for topic in due:
            t0 = time.monotonic()
            run_id = db.start_run(client, topic.job)
            stats: dict[str, Any] = {"ai_calls": 0}
            problems: list[str] = []
            try:
                if topic.key == "glitch":
                    units += discover_glitches(store, http, now, stats)
                else:
                    keep, u = search_candidates(store, http, topic, now, stats)
                    units += u
                    store.save_videos([video_row(d, topic.key, status="active") for d in keep[:TRIAGE_PER_RUN]])
                    stats["new_videos"] = len(keep[:TRIAGE_PER_RUN])
            except Exception as exc:  # noqa: BLE001
                stats["discover_error"] = f"{type(exc).__name__}: {exc}"[:400]
                problems.append(f"YouTube search ({topic.key}): failed ({stats['discover_error'][:160]})")

            if topic.key == "glitch":
                units += comments_stage(store, http, now, stats, t0)
            watch_stage(store, http, topic, now, stats, t0)
            if topic.key == "glitch":
                identify_watched(store, now, stats)
            else:
                link_items(store, topic, now, stats)
            stats["updated"] = update_targets(store, now_iso)

            counts = {f"YouTube {topic.key} search": stats["search_found"]} if "search_found" in stats else {}
            problems += health.check_counts(counts, health.previous_counts(client, topic.job))
            stats["counts"] = counts
            stats["youtube_units"] = units
            print(f"youtube {topic.key}: {json.dumps(stats, default=str)}")
            db.finish_run(client, run_id, new_articles=stats.get("new_videos", 0),
                          new_stories=stats.get("new_glitches", 0) + stats.get("new_secrets", 0) + stats.get("new_tricks", 0),
                          ai_calls=stats["ai_calls"], errors=stats)
            if problems:
                health.report(client, f"YouTube {topic.key}s", problems)
            units = 0
    try:
        housekeeping(client, now)
    except Exception as exc:  # noqa: BLE001
        print(f"housekeeping failed: {exc}")
    return 0


def comments_stage(store: Store, http, now: datetime, stats: dict[str, Any], t0: float) -> int:
    now_iso = now.isoformat()
    before = (now - timedelta(hours=RECHECK_HOURS)).isoformat()
    too_old = (now - timedelta(days=RECHECK_MAX_AGE_DAYS)).isoformat()
    linked = {l["video_id"] for l in store.links if l.get("glitch_slug")}
    due = [v for v in store.videos.values() if v.get("topic") == "glitch" and v.get("status") == "active"
           and v["video_id"] in linked and (not v.get("comments_checked_at") or v["comments_checked_at"] < before)
           and (v.get("published_at") or now_iso) > too_old]
    due.sort(key=lambda v: (v.get("comments_checked_at") is not None, -(v.get("views") or 0)))
    units = checked = 0
    for v in due[:COMMENT_CHECKS_PER_RUN]:
        if time.monotonic() - t0 > COMMENTS_BUDGET_S:
            stats["comments_budget_hit"] = True
            break
        try:
            u, n = check_comments(store, http, v, now_iso)
            units += u
            stats["ai_calls"] += n
            checked += 1
        except Exception as exc:  # noqa: BLE001
            stats["comments_error"] = f"{type(exc).__name__}: {exc}"[:300]
    stats["comments_checked"] = checked
    return units


def watch_stage(store: Store, http, topic: Topic, now: datetime, stats: dict[str, Any], t0: float) -> None:
    now_iso = now.isoformat()
    if topic.key == "glitch":
        entries = store.entries("glitch_slug")
        queue = []
        for slug, es in entries.items():
            g = store.glitches.get(slug) or {}
            if g.get("kind") != "glitch":
                continue
            live = [e for e in es if e["video"].get("status") == "active"]
            watched = [e for e in live if e["video"].get("analyzed_at")]
            if watched and g.get("place") and any(e["link"].get("location_confidence") == "high" for e in watched):
                continue
            todo = [e for e in live if not e["video"].get("analyzed_at") and e["video"].get("verdict") not in ("patched", "fake")]
            if todo:
                queue.append((not g.get("place"), max(todo, key=entry_score)["video"]))
        linked = {l["video_id"] for l in store.links}
        queue += [(True, v) for v in store.videos.values() if v.get("topic") == "glitch" and v.get("status") == "active"
                  and not v.get("analyzed_at") and v["video_id"] not in linked]
        queue.sort(key=lambda x: (x[0], x[1].get("views") or 0), reverse=True)
        videos = [v for _, v in queue]
    else:
        videos = [v for v in store.videos.values() if v.get("topic") == topic.key and v.get("status") == "active"
                  and not v.get("analyzed_at")]
        videos.sort(key=lambda v: v.get("views") or 0, reverse=True)
    watched = 0
    for v in videos[: topic.watches]:
        if time.monotonic() - t0 > TIME_BUDGET_S:
            stats["watch_budget_hit"] = True
            break
        try:
            if topic.key == "glitch":
                watch_glitch(store, http, v, now_iso)
                stats["ai_calls"] += 1
            else:
                watch_compilation_video(store, http, v, topic, now, stats)
            watched += 1
        except Exception as exc:  # noqa: BLE001
            stats["watch_error"] = f"{type(exc).__name__}: {exc}"[:300]
    stats["watched"] = watched


def probe(video_id: str, topic_key: str) -> int:
    """Dry run on one video. Writes nothing."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as http:
        details, _ = yt.fetch_video_details(http, YOUTUBE_API_KEY, [video_id])
        if not details:
            print("video not found")
            return 1
        d = details[0]
        print("title:", d["title"], "| views:", d["views"], "| prefilter:", prefilter(d, TOPICS[topic_key]))
        if topic_key == "glitch":
            newest, _ = yt.fetch_comments(http, YOUTUBE_API_KEY, video_id, d["channel_id"], "time", 100)
            report, _ = classify_comments(d["title"], newest)
            counts, fake = comment_counts(newest, report)
            print("comments:", len(newest), counts, "verdict:", comment_verdict(counts, fake))
            print("summary:", report.summary, "| platforms:", report.platform_notes, "| clues:", report.location_clues)
            print("scam:", scam_check(d["description"], [c["text"] for c in newest if c["by_creator"]], report.creator_sells))
            a, model = watch_video(http, video_id, d["title"], d["duration_s"], report.location_clues)
            print("watched by", model)
            print(json.dumps(a.model_dump(), indent=1, ensure_ascii=False))
        else:
            comp, model = watch_compilation(http, video_id, d["title"], d["duration_s"], topic_key)
            print("watched by", model, "| items:", len(comp.items))
            print(json.dumps(comp.model_dump(), indent=1, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="YouTube as a source for glitches, tricks and secrets")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--topic", choices=list(TOPICS))
    ap.add_argument("--probe", metavar="VIDEO_ID")
    args = ap.parse_args()
    try:
        if args.probe:
            return probe(args.probe, args.topic or "glitch")
        return run(force=args.force, only=args.topic)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
