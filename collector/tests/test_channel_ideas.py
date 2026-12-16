import json
from datetime import datetime, timedelta, timezone

import youtube_api
from ai.ideas import build_ideas_prompt, parse_ideas
from channel_ideas import (
    ideas_to_rows,
    should_generate,
    split_by_format,
    top_keywords,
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


def test_split_prefers_gta_titles():
    rows = [
        _v("Minecraft parkour live", 30, 99999),
        _v("GTA 6 drift short", 30, 100),
        _v("GTA 6 ragdoll short", 30, 90),
        _v("#gta6 stunt jump", 30, 80),
    ]
    _, shorts = split_by_format(rows)
    assert "Minecraft parkour live" not in [v["title"] for v in shorts]


def test_top_keywords_counts_across_videos():
    vids = [{"topic_keywords": ["drift", "challenge"]}, {"topic_keywords": ["drift"]}]
    assert top_keywords(vids)[0] == "drift"


# --- AI output ---------------------------------------------------------------
IDEAS_JSON = {
    "long_form": [
        {
            "title": "GTA 6 Drift Challenge, But Every Crash Downgrades My Car",
            "category": "Challenge",          # normalized to "challenge"
            "hook": "One crash and I lose a part.",
            "angle": "escalating stakes",
            "outline": ["Rules", "First runs", "Downgrades", "Final run"],
            "why_now": "Drift videos pull 30K views/hour",
            "potential": 12,                  # clamped to 10
            "trend_refs": ["drift challenge"],
        }
    ],
    "shorts": [
        {"title": "Longest ragdoll fall in GTA 6?", "category": "made-up",
         "outline": "one beat", "potential": "7"},
    ],
}


def test_parse_ideas_with_fences_and_coercion():
    batch = parse_ideas("```json\n" + json.dumps(IDEAS_JSON) + "\n```")
    assert batch.long_form[0].potential == 10
    assert batch.long_form[0].category == "challenge"
    assert batch.shorts[0].category == "other"   # unknown category falls back
    assert batch.shorts[0].outline == ["one beat"]
    assert batch.shorts[0].potential == 7


def test_ideas_to_rows_kinds_and_category():
    batch = parse_ideas(json.dumps(IDEAS_JSON))
    rows = ideas_to_rows(batch, NOW, "gemini:test")
    assert [r["kind"] for r in rows] == ["long", "short"]
    assert rows[0]["based_on"] == {"category": "challenge", "trends": ["drift challenge"]}
    assert rows[0]["status"] == "new"
    assert rows[0]["batch_at"] == NOW.isoformat()


def test_build_prompt_is_gameplay_not_news():
    system, user = build_ideas_prompt(
        game="GTA 6",
        long_videos=[{"title": "GTA 6 Drift Challenge", "channel": "X", "views": 5, "view_velocity": 900}],
        short_videos=[],
        keywords=["drift"],
        recent_titles=["Old idea title"],
        feedback=[{"status": "used", "kind": "short", "title": "Ragdoll short"}],
        n_long=6,
        n_short=8,
    )
    assert "exactly 6 long_form" in system and "8 shorts" in system
    assert "Never pitch news" in system
    assert "GTA 6 GAMEPLAY" in system
    assert "Old idea title" in user and "GTA 6 Drift Challenge" in user
    assert "news" not in user.lower()
