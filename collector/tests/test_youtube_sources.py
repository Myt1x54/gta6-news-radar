import json

import youtube_api as yt
import youtube_sources as ys
from ai.videos import (
    CommentLabel,
    CommentReport,
    Compilation,
    VideoAnalysis,
    build_compilation_body,
    build_watch_body,
    parse_compilation,
    parse_watch_response,
)

G, S, T = ys.TOPICS["glitch"], ys.TOPICS["secret"], ys.TOPICS["trick"]


def vid(title, views=50_000, desc="", lang=None, dur=480):
    return {"title": title, "description": desc, "views": views, "language": lang, "duration_s": dur}


def test_prefilter_glitch_titles():
    assert ys.prefilter(vid("NEW GTA 6 MONEY GLITCH! *AFTER PATCH* SODA STORE ANY CHAPTER"), G) is None
    assert ys.prefilter(vid("I Found GTA 6's Swing Glitch..."), G) is None
    # outfit glitches are now included (client asked for them)
    assert ys.prefilter(vid("👀LUCIA BOTTOMLESS GLITCH! Very easy NEW GTA 6 Method"), G) is None
    assert ys.prefilter(vid("GTA 5 money glitch solo"), G) == "not GTA 6"
    assert ys.prefilter(vid("GTA 6: 50 Tips I Wish I Knew Sooner"), G) == "not a glitch video"
    assert ys.prefilter(vid("NEW GTA 6 money glitch", views=300), G) == "LOW_VIEWS"
    assert ys.prefilter(vid("GTA 6 glitch de dinero", lang="es"), G) == "not English"
    assert ys.prefilter(vid("GTA 6 glitch stream", dur=3 * 3600), G) == "too long"


def test_prefilter_secret_and_trick_titles():
    assert ys.prefilter(vid("GTA 6: 25 Easter Eggs You Missed", dur=1500), S) is None
    assert ys.prefilter(vid("GTA 6 Ghost Location (Real)"), S) is None
    assert ys.prefilter(vid("GTA 6 money glitch"), S) == "not a secret video"
    assert ys.prefilter(vid("GTA 6: 50 Tips I Wish I Knew Sooner", dur=2400), T) is None  # long is fine here
    assert ys.prefilter(vid("GTA 6 review"), T) == "not a trick video"


def test_guess_category_outfit():
    assert ys.guess_category("LUCIA BOTTOMLESS GLITCH") == "outfit"
    assert ys.guess_category("GTA 6 God Mode Glitch") == "invincibility"
    assert ys.guess_category("Out of map glitch") == "access"
    assert ys.guess_category("Soda store money dupe") == "money"


def _comments(*items):
    return [{"text": t, "age_days": d, "published_at": f"2026-12-{31 - d:02d}T00:00:00Z", "by_creator": c}
            for t, d, c in items]


def test_comment_counts_ignore_creator_and_bots():
    comments = _comments(("Legend works with drug stash as well", 1, False), ("Doesn't work", 1, False),
                         ("None of these work on PlayStation", 1, False), ("I'm not a bot, this works wonders", 1, False),
                         ("Buy cash in my bio", 1, True), ("worked for me last week", 20, False))
    report = CommentReport(labels=[CommentLabel(i=0, label="works"), CommentLabel(i=1, label="fails"),
                                   CommentLabel(i=2, label="fails"), CommentLabel(i=3, label="bot"),
                                   CommentLabel(i=4, label="works"), CommentLabel(i=5, label="works")])
    c, fake = ys.comment_counts(comments, report)
    assert (c["works_7d"], c["fails_7d"], c["works_total"], c["fails_total"]) == (1, 2, 2, 2)
    assert c["last_works_at"].startswith("2026-12-30") and fake == 0


def test_comment_verdict():
    base = dict(works_7d=0, fails_7d=0, patched_7d=0, works_total=0, fails_total=0, patched_total=0)
    assert ys.comment_verdict({**base, "works_7d": 6, "fails_7d": 1}) == "works"
    assert ys.comment_verdict({**base, "works_7d": 1, "fails_7d": 4}) == "fails"
    assert ys.comment_verdict({**base, "works_7d": 3, "fails_7d": 2}) == "mixed"
    assert ys.comment_verdict({**base, "works_7d": 1, "patched_7d": 3}) == "patched"
    assert ys.comment_verdict({**base, "works_7d": 1}) == "unknown"
    assert ys.comment_verdict({**base, "works_total": 5}) == "works"  # quiet week -> all comments
    assert ys.comment_verdict({**base, "works_7d": 1, "fails_7d": 4}, fake=4) == "fake"


def test_scam_check_real_pinned_comment():
    pinned = ("Looking for a GTA 6 cash, a custom Story Mode save, or PlayStation Platinum Trophy? "
              "Tap my channel name. CODE NEON FOR % OFF!")
    assert ys.scam_check("", [pinned], False)[0]
    assert not ys.scam_check("Subscribe for more glitches", ["thanks for watching"], False)[0]


def E(video, **link):
    return {"video": {"status": "active", "channel": "Neon", "title": "t", **video}, "link": link}


def test_best_entry_prefers_working_and_located():
    a = E({"video_id": "a", "verdict": "works", "views": 10_000}, place="Soda store")
    b = E({"video_id": "b", "verdict": "fails", "views": 900_000})
    c = E({"video_id": "c", "status": "rejected", "verdict": "works", "views": 9_000_000})
    assert ys.best_entry([a, b, c])["video"]["video_id"] == "a"


def test_glitch_update_curated_keeps_its_steps_gets_location():
    g = {"slug": "tank", "origin": "curated", "kind": "glitch", "place": None, "steps": ["curated step"],
         "status": "works", "sources": []}
    e = E({"video_id": "x", "verdict": "works", "views": 5000, "analysis": {"effect": "A free tank"}},
          place="Moses' garage", region="vice-city", location_confidence="high", location_how="Behind the docks",
          steps=[{"at_s": 30, "text": "video step"}], start_s=0)
    f = ys.glitch_update(g, [e], "now")
    assert f["place"] == "Moses' garage" and f["region"] == "vice-city" and f["video_id"] == "x"
    assert "steps" not in f and "status" not in f  # curated method + status stay
    assert f["sources"][0]["url"].endswith("watch?v=x")


def test_glitch_update_youtube_glitch_status_follows_comments():
    g = {"slug": "soda", "origin": "youtube", "kind": "glitch", "status": "reported", "steps": [], "sources": []}
    e = E({"video_id": "y", "verdict": "patched", "views": 40_000,
           "comments_summary": "Several people say it stopped working after the update."},
          steps=[{"at_s": 5, "text": "Go to the soda store"}], summary="s")
    f = ys.glitch_update(g, [e], "now")
    assert f["status"] == "patched" and f["status_changed_at"] == "now"
    assert f["steps"] == ["Go to the soda store"] and f["enriched_at"] == "now"
    assert f["status_note"].startswith("Several people")


def test_secret_update_adds_video_and_fills_unknown_area_only():
    s = {"slug": "ghost", "origin": "everyeasteregg", "place": None, "region": "unknown", "region_inferred": False,
         "where_text": "Our own text", "sources": [{"url": "u", "site": "Every Easter Egg"}], "confirmed_count": 1}
    e = E({"video_id": "v1", "verdict": "unknown", "views": 300_000, "channel": "TGG"},
          place="Lake Leonida pier", region="grassrivers", location_how="North end", location_confidence="high",
          start_s=272)
    f = ys.secret_update(s, [e])
    assert f["video_id"] == "v1" and f["place"] == "Lake Leonida pier" and f["region"] == "grassrivers"
    assert "where_text" not in f  # our own write-up stays
    assert f["sources"][-1]["url"].endswith("watch?v=v1&t=272s") and f["confirmed_count"] == 2
    known = {**s, "place": "Pier", "region": "vice-city"}
    f2 = ys.secret_update(known, [e])
    assert "place" not in f2 and "region" not in f2


def test_new_rows():
    v = {"video_id": "389GVMIMqbU", "title": "MONEY GLITCH", "channel": "Neon"}
    r = ys.new_glitch_row("Soda Store Stash Bag Duplication", "One sentence.", v, "soda", "2026-12-31")
    assert r["origin"] == "youtube" and r["status"] == "reported" and r["category"] == "money"
    assert r["enriched_at"] is None and r["video_id"] == "389GVMIMqbU"
    item = Compilation.model_validate({"items": [{"name": "Ghost ship", "start_s": 95, "place": "Off Vice Beach",
                                                  "region": "Vice City", "is_paranormal": True,
                                                  "steps": ["Wait for fog at night"]}]}).items[0]
    sr = ys.new_secret_row(item, v, "ghost-ship", "2026-12-31", "now")
    assert sr["category"] == "paranormal" and sr["region"] == "vice-city" and sr["origin"] == "youtube"
    assert sr["sources"][0]["url"].endswith("&t=95s") and sr["steps"] == ["Wait for fog at night"]


def test_watch_body_clips_long_videos_and_parses():
    body = build_watch_body("abc", "t", 3600, "Yasmani's shop")
    part = body["contents"][0]["parts"][0]
    assert part["fileData"]["fileUri"].endswith("watch?v=abc") and part["videoMetadata"]["endOffset"] == "900s"
    assert "endOffset" not in build_watch_body("abc", "t", 300, None)["contents"][0]["parts"][0]["videoMetadata"]
    assert "Yasmani" in body["contents"][0]["parts"][1]["text"]
    payload = {"candidates": [{"content": {"parts": [{"text": json.dumps({
        "name": "Soda glitch", "place": "Soda store", "region": "Vice City", "location_at_s": 74,
        "location_confidence": "HIGH", "steps": ["Grab the bag", {"at_s": 80, "text": "Climb"}]})}]}}]}
    a = parse_watch_response(payload)
    assert isinstance(a, VideoAnalysis) and a.region == "vice-city" and a.location_confidence == "high"
    assert a.steps[0].text == "Grab the bag" and a.steps[1].at_s == 80


def test_compilation_body_and_parse():
    body = build_compilation_body("abc", "25 easter eggs", 3600, "secret")
    meta = body["contents"][0]["parts"][0]["videoMetadata"]
    assert meta["endOffset"] == "1800s" and meta["fps"] == 0.25
    assert "easter egg" in body["contents"][0]["parts"][1]["text"]
    payload = {"candidates": [{"content": {"parts": [{"text": json.dumps([
        {"name": "UFO", "start_s": 12, "region": "Mount Kalaga", "location_confidence": "high"},
        {"name": "Skunk ape", "start_s": 300}])}]}}]}
    c = parse_compilation(payload)
    assert [i.name for i in c.items] == ["UFO", "Skunk ape"] and c.items[0].region == "mount-kalaga"


def test_parse_comments_marks_creator():
    payload = {"items": [
        {"snippet": {"topLevelComment": {"snippet": {"textOriginal": "works!", "publishedAt": "2026-12-30T00:00:00Z",
                                                     "authorChannelId": {"value": "UCx"}, "likeCount": 3}}}},
        {"snippet": {"topLevelComment": {"snippet": {"textOriginal": "buy cash", "publishedAt": "2026-12-30T00:00:00Z",
                                                     "authorChannelId": {"value": "UCcreator"}}}}},
    ]}
    out = yt.parse_comments(payload, "UCcreator")
    assert [c["by_creator"] for c in out] == [False, True] and out[0]["likes"] == 3


def test_vague_single_glitch_titles_are_kept_for_watching():
    keep = ["This Glitch Lets You Own Any Vehicle in GTA 6 #gta6 #gtavi #gaming #shorts",
            "The Invincibility Glitch in GTA 6 is Insane!",
            "*NEVER SEEN* NEW GTA 6 MONEY GLITCH! 1 MILLION PER MIN! GTA 6 MONEY GLITCH! GTA 6 GLITCHES",
            "Whoever Found This Glitch is a Genius - GTA6"]
    drop = ["Free GTA 6 *Unpatched Glitch* 😭✌️ #GTA5 #GTA6 #Target #YouTubeShorts",
            "GTA VI Facts and Glitches You Don't Know #4",
            "I Tested VIRAL GTA 6 TikTok Glitches & They Actually WORKED...",
            "Grand Theft Auto 6 IS A PERFECTLY BALANCED GAME WITH NO EXPLOITS",
            "GTA Glitches That BROKE the Game! #gta #gtaonline #gta6",
            "He Found A Real Life Glitch To Get GTA 6 Cheap 😂🎮"]
    maybe = lambda t: bool(ys.MAYBE_GLITCH.search(t)) and not ys.NOT_ONE_GLITCH.search(t)
    assert all(maybe(t) for t in keep), [t for t in keep if not maybe(t)]
    assert not any(maybe(t) for t in drop), [t for t in drop if maybe(t)]


def test_stored_details_round_trip_for_other_topics():
    row = {"video_id": "car", "title": "How To Launch Your Car in GTA 6", "raw_description": "", "views": 15_000_000,
           "duration_s": 40, "status": "rejected", "reject_reason": "not a glitch video", "topic": "glitch"}
    d = ys.stored_details(row)
    assert d["_stored"] and ys.prefilter(d, T) is None and ys.prefilter(d, S) == "not a secret video"


def test_triage_keys_echoed_as_numbers_are_accepted():
    from ai.dedupe import VerdictList
    out = VerdictList.model_validate({"verdicts": [{"key": 0, "on_topic": True}]})
    assert out.verdicts[0].key == "0"
