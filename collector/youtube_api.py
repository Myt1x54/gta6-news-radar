"""YouTube Data API v3 helpers for the trends job.

Parsing / math functions are split from the HTTP calls so they're unit-testable
with sample payloads. Quota costs: search.list = 100 units, videos.list = 1 unit.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

API_BASE = "https://www.googleapis.com/youtube/v3"
SEARCH_COST = 100
VIDEOS_COST = 1

_WORD_RE = re.compile(r"[a-z0-9]+")
# Words too generic to be a useful trend topic (GTA boilerplate + video filler).
_STOP = {
    "gta", "grand", "theft", "auto", "vi", "game", "games", "rockstar",
    "the", "a", "an", "of", "for", "to", "in", "on", "and", "or", "new", "ii",
    "video", "videos", "official", "watch", "full", "part", "update", "news",
    "explained", "review", "reaction", "vs", "you", "your", "this", "that",
    "how", "why", "what", "is", "are", "with", "all", "get", "now",
    "has", "was", "were", "not", "shorts", "gaming", "live", "stream",
    "playthrough", "gameplay", "funny", "moments", "best", "top", "his", "her",
}


def _tokens(text: str | None) -> list[str]:
    return [w for w in _WORD_RE.findall((text or "").lower()) if len(w) > 2 and w not in _STOP]


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def compute_velocity(views: int | None, published_at: datetime | None, now: datetime | None = None) -> float:
    """Views per hour since upload (min 1h to avoid brand-new spikes)."""
    if not views or not published_at:
        return 0.0
    now = now or datetime.now(timezone.utc)
    hours = max(1.0, (now - published_at).total_seconds() / 3600.0)
    return round(views / hours, 2)


def extract_topic_keywords(title: str | None, tags: list[str] | None = None, limit: int = 6) -> list[str]:
    """Distinguishing keywords from a video title (+ optional tags), de-duped."""
    words = _tokens(title)
    for tag in (tags or [])[:5]:
        words.extend(_tokens(tag))
    out: list[str] = []
    for w in words:
        if w not in out:
            out.append(w)
    return out[:limit]


_ISO_DUR_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_iso_duration(value: str | None) -> int | None:
    """ISO-8601 video duration (e.g. 'PT1M5S') -> seconds. None if unparseable."""
    if not value:
        return None
    m = _ISO_DUR_RE.match(value)
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def parse_search_ids(payload: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for item in payload.get("items", []):
        vid = (item.get("id") or {}).get("videoId")
        if vid:
            ids.append(vid)
    return ids


def parse_videos(payload: dict[str, Any], now: datetime | None = None) -> list[dict[str, Any]]:
    """Turn a videos.list response into trend rows (with velocity + keywords)."""
    now = now or datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    for item in payload.get("items", []):
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        published = _parse_dt(snippet.get("publishedAt"))
        views = int(stats["viewCount"]) if stats.get("viewCount") is not None else None
        title = snippet.get("title")
        row = {
            "video_id": item.get("id"),
            "channel": snippet.get("channelTitle"),
            "title": title,
            "published_at": published.isoformat() if published else None,
            "views": views,
            "view_velocity": compute_velocity(views, published, now),
            "topic_keywords": extract_topic_keywords(title, snippet.get("tags")),
        }
        # Only present when contentDetails was requested (ideas job); the trends
        # job doesn't ask for it, so its rows keep matching the table columns.
        if "contentDetails" in item:
            row["duration_s"] = parse_iso_duration(item["contentDetails"].get("duration"))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# HTTP (network)
# ---------------------------------------------------------------------------
def search_recent(
    http,
    api_key: str,
    query: str,
    published_after_iso: str,
    max_results: int = 50,
    duration: str | None = None,
    language: str | None = None,
) -> tuple[list[str], int]:
    """search.list, most-viewed first. `duration`: 'short' (<4m), 'medium'
    (4-20m) or 'long' (>20m) to filter by video length. `language` (e.g. 'en')
    biases results toward that language."""
    params = {
        "key": api_key,
        "q": query,
        "part": "snippet",
        "type": "video",
        "order": "viewCount",
        "publishedAfter": published_after_iso,
        "maxResults": max_results,
    }
    if duration:
        params["videoDuration"] = duration
    if language:
        params["relevanceLanguage"] = language
    resp = http.get(f"{API_BASE}/search", params=params, timeout=25)
    resp.raise_for_status()
    return parse_search_ids(resp.json()), SEARCH_COST


def fetch_video_stats(
    http,
    api_key: str,
    video_ids: list[str],
    now: datetime | None = None,
    with_duration: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    if not video_ids:
        return [], 0
    units = 0
    rows: list[dict[str, Any]] = []
    part = "snippet,statistics,contentDetails" if with_duration else "snippet,statistics"
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i : i + 50]
        resp = http.get(
            f"{API_BASE}/videos",
            params={
                "key": api_key,
                "id": ",".join(chunk),
                "part": part,
            },
            timeout=25,
        )
        resp.raise_for_status()
        rows.extend(parse_videos(resp.json(), now))
        units += VIDEOS_COST
    return rows, units


# ---------------------------------------------------------------------------
# glitch videos: full details + comments
# ---------------------------------------------------------------------------
COMMENTS_COST = 1


def parse_video_details(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for item in payload.get("items", []):
        sn, st = item.get("snippet", {}), item.get("statistics", {})
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
        out.append({
            "video_id": item.get("id"),
            "title": sn.get("title") or "",
            "description": sn.get("description") or "",
            "channel": sn.get("channelTitle"),
            "channel_id": sn.get("channelId"),
            "published_at": sn.get("publishedAt"),
            "language": sn.get("defaultAudioLanguage") or sn.get("defaultLanguage"),
            "duration_s": parse_iso_duration((item.get("contentDetails") or {}).get("duration")),
            "views": int(st["viewCount"]) if st.get("viewCount") else None,
            "likes": int(st["likeCount"]) if st.get("likeCount") else None,
            "comment_count": int(st["commentCount"]) if st.get("commentCount") else None,
            "thumbnail_url": thumb,
        })
    return out


def fetch_video_details(http, api_key: str, video_ids: list[str]) -> tuple[list[dict[str, Any]], int]:
    rows, units = [], 0
    for i in range(0, len(video_ids), 50):
        resp = http.get(
            f"{API_BASE}/videos",
            params={"key": api_key, "id": ",".join(video_ids[i : i + 50]),
                    "part": "snippet,statistics,contentDetails"},
            timeout=25,
        )
        resp.raise_for_status()
        rows += parse_video_details(resp.json())
        units += VIDEOS_COST
    return rows, units


def parse_comments(payload: dict[str, Any], channel_id: str | None, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    out = []
    for item in payload.get("items", []):
        top = ((item.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}
        text = (top.get("textOriginal") or top.get("textDisplay") or "").strip()
        if not text:
            continue
        published = _parse_dt(top.get("publishedAt"))
        out.append({
            "text": text,
            "published_at": published.isoformat() if published else None,
            "age_days": max(0, (now - published).days) if published else None,
            "likes": top.get("likeCount") or 0,
            "by_creator": bool(channel_id) and (top.get("authorChannelId") or {}).get("value") == channel_id,
        })
    return out


def fetch_comments(http, api_key: str, video_id: str, channel_id: str | None,
                   order: str = "time", max_results: int = 100) -> tuple[list[dict[str, Any]], int]:
    """Newest (or top) comments. Returns ([], 1) when comments are disabled."""
    resp = http.get(
        f"{API_BASE}/commentThreads",
        params={"key": api_key, "videoId": video_id, "part": "snippet", "order": order,
                "maxResults": max_results, "textFormat": "plainText"},
        timeout=25,
    )
    if resp.status_code == 403 and "commentsDisabled" in resp.text:
        return [], COMMENTS_COST
    resp.raise_for_status()
    return parse_comments(resp.json(), channel_id), COMMENTS_COST


def search_ids(http, api_key: str, query: str, published_after_iso: str,
               max_results: int = 50, order: str = "viewCount") -> tuple[list[str], int]:
    resp = http.get(
        f"{API_BASE}/search",
        params={"key": api_key, "q": query, "part": "snippet", "type": "video", "order": order,
                "publishedAfter": published_after_iso, "maxResults": max_results,
                "relevanceLanguage": "en"},
        timeout=25,
    )
    resp.raise_for_status()
    return parse_search_ids(resp.json()), SEARCH_COST
