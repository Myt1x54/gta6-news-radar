import json
from datetime import datetime, timedelta, timezone

import youtube_api
from ai.ideas import build_ideas_prompt, parse_ideas
from channel_ideas import (
    assign_story_refs,
    ideas_to_rows,
    should_generate,
    split_by_format,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


# --- durations ---------------------------------------------------------------
def test_parse_iso_duration():
    assert youtube_api.parse_iso_duration("PT45S") == 45
    assert youtube_api.parse_iso_duration("PT1M5S") == 65
    assert youtube_api.parse_iso_duration("PT12M") == 720
    assert youtube_api.parse_iso_duration("PT1H2M3S") == 3723
    assert youtube_api.parse_iso_duration("P1D") == 86400
    assert youtube_api.parse_iso_duration("") is None
    assert youtube_api.parse_iso_duration("garbage") is None


def test_parse_videos_duration_only_when_requested():
    item = {
        "id": "v1",
        "snippet": {"title": "GTA 6 leak", "publishedAt": "2026-12-16T10:00:00Z"},
        "statistics": {"viewCount": "1000"},
    }
    without = youtube_api.parse_videos({"items": [item]}, NOW)[0]
    assert "duration_s" not in without  # trends table has no such column
    with_dur = youtube_api.parse_videos(
        {"items": [{**item, "contentDetails": {"duration": "PT50S"}}]}, NOW
    )[0]
    assert with_dur["duration_s"] == 50


# --- refresh gate ------------------------------------------------------------
def test_generates_when_no_batches():
    ok, reason = should_generate(None, None, NOW)
    assert ok and "no batches" in reason


def test_skips_fresh_batch():
    ok, _ = should_generate(NOW - timedelta(hours=3), None, NOW, refresh_hours=11)
    assert not ok


def test_generates_when_batch_stale():
    ok, _ = should_generate(
        NOW - timedelta(hours=12), NOW - timedelta(hours=12), NOW, refresh_hours=11
    )
    assert ok


def test_backs_off_after_recent_failed_attempt():
    # batch is stale but an attempt (that failed) ran 20 minutes ago
    ok, reason = should_generate(
        NOW - timedelta(hours=15), NOW - timedelta(minutes=20), NOW,
        refresh_hours=11, retry_minutes=60,
    )
    assert not ok and "attempt" in reason


def test_force_overrides_everything():
    ok, _ = should_generate(NOW, NOW, NOW, force=True)
    assert ok


# --- shorts vs long ----------------------------------------------------------
def _v(title, dur, vel):
    return {"title": title, "duration_s": dur, "view_velocity": vel}


def test_split_by_format():
    rows = [
        _v("GTA 6 map short", 40, 900),
        _v("GTA 6 trailer breakdown", 720, 500),
        _v("GTA 6 price short", 55, 2000),
        _v("GTA 6 theory", 600, 1500),
        _v("GTA 6 mid video", 200, 9999),   # 3m20s: neither bucket
        _v("GTA 6 dead video", 30, 0),      # no velocity: dropped
        _v("GTA 6 everything we know", 900, 100),
    ]
    longs, shorts = split_by_format(rows)
    assert [v["title"] for v in shorts] == ["GTA 6 price short", "GTA 6 map short"]
    assert [v["title"] for v in longs] == [
        "GTA 6 theory", "GTA 6 trailer breakdown", "GTA 6 everything we know",
    ]


def test_split_prefers_gta6_titles():
    rows = [
        _v("GTA 5 parkour live", 30, 99999),
        _v("GTA 6 leak short", 30, 100),
        _v("GTA 6 price short", 30, 90),
        _v("#gta6 vice city", 30, 80),
    ]
    _, shorts = split_by_format(rows)
    assert "GTA 5 parkour live" not in [v["title"] for v in shorts]


# --- AI output ---------------------------------------------------------------
IDEAS_JSON = {
    "long_form": [
        {
            "title": "GTA 6's $400 Box: Everything Inside",
            "hook": "Four hundred dollars, and no game.",
            "angle": "value breakdown",
            "outline": ["What's in it", "Price vs RDR2", "Verdict"],
            "why_now": "Collector videos pull 30K views/hour",
            "potential": 12,                 # clamped to 10
            "trend_refs": ["collector edition"],
            "story_refs": ["S1", "S9"],      # S9 doesn't exist -> dropped
        }
    ],
    "shorts": [
        {"title": "No game in the $400 box?!", "outline": "one beat", "potential": "7"},
    ],
}


def test_parse_ideas_with_fences_and_coercion():
    batch = parse_ideas("```json\n" + json.dumps(IDEAS_JSON) + "\n```")
    assert batch.long_form[0].potential == 10
    assert batch.shorts[0].outline == ["one beat"]
    assert batch.shorts[0].potential == 7


def test_ideas_to_rows_maps_refs_and_kinds():
    batch = parse_ideas(json.dumps(IDEAS_JSON))
    rows = ideas_to_rows(batch, NOW, "gemini:test", {"S1": "story-uuid-1"})
    assert [r["kind"] for r in rows] == ["long", "short"]
    assert rows[0]["based_on"]["story_ids"] == ["story-uuid-1"]
    assert rows[0]["status"] == "new"
    assert rows[0]["batch_at"] == NOW.isoformat()


def test_build_prompt_contains_signals():
    stories, ref_map = assign_story_refs([{"id": "u1", "headline": "Trailer 3 date leaked"}])
    assert ref_map == {"S1": "u1"}
    system, user = build_ideas_prompt(
        long_videos=[{"title": "GTA 6 Trailer 3 theory", "channel": "TGG", "views": 5, "view_velocity": 900}],
        short_videos=[],
        keywords=["trailer"],
        stories=stories,
        recent_titles=["Old idea title"],
        feedback=[{"status": "used", "kind": "short", "title": "Map short"}],
        n_long=6,
        n_short=8,
    )
    assert "exactly 6 long_form" in system and "8 shorts" in system
    assert '"ref": "S1"' in user
    assert "Old idea title" in user
    assert "GTA 6 Trailer 3 theory" in user
