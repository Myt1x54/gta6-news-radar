from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discovery
import glitches_sync
import health
import secrets_sync
from ai import dedupe

SCOOP_HTML = """<main><article class="prose">
<h2>Key facts</h2><p>intro</p>
<h2 id="easter-eggs">Easter eggs</h2>
<h3 id="arthur-hat">Arthur Morgan's hat</h3><p>A hat on a rock. <a href="/guides/gta-6-arthur-hat/">Full guide</a></p>
<h2>Secrets</h2>
<h3 id="the-skunk-ape">The Skunk Ape</h3><p>Leonida's Bigfoot, at night.</p>
<p>Full guide: <a href="/walkthrough/x/">walk</a> <a href="/guides/gta-6-skunk-ape-bigfoot/">guide</a></p>
<h2>Unconfirmed claims</h2><h3 id="rumour">A rumour</h3><p>no</p>
</article></main>"""

TIPS_HTML = """<main><section id="combat"><article id="whistle"><h3>Whistle to draw a guard</h3>
<span class="status-badge">Several sources</span><p>Press up to whistle.</p></article></section>
<section id="mistakes"><p>no articles</p></section></main>"""


def test_parse_scoop_index_sections_and_guides():
    items = discovery.parse_scoop_index(SCOOP_HTML)
    assert [i["key"] for i in items] == ["scoop:arthur-hat", "scoop:the-skunk-ape"]  # rumours skipped
    assert items[0]["category"] == "reference" and items[1]["category"] == "secret"
    assert items[1]["guide_url"] == "https://gtascoop.com/guides/gta-6-skunk-ape-bigfoot/"
    assert items[1]["url"].endswith("#the-skunk-ape")
    assert "Bigfoot" in items[1]["text"]


def test_parse_tips():
    items = discovery.parse_tips(TIPS_HTML)
    assert len(items) == 1 and items[0]["key"] == "tips:whistle"
    assert "Several sources" in items[0]["text"]


def test_glitch_headlines_filter():
    arts = [
        {"url": "u1", "url_hash": "a" * 64, "title": "New GTA 6 Glitch Lets Players Register a Tank"},
        {"url": "u2", "url_hash": "b" * 64, "title": "GTA 6 sales pass 50 million"},
        {"url": "u3", "url_hash": "c" * 64, "title": "Money dupe exploit still works after patch"},
    ]
    assert [c["url"] for c in discovery.glitch_headlines(arts)] == ["u1", "u3"]


def test_triage_discards_hallucinated_match(monkeypatch):
    monkeypatch.setattr(dedupe, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(dedupe, "GROQ_API_KEY", None)
    monkeypatch.setattr(
        dedupe.providers, "call_gemini",
        lambda *a, **k: '{"verdicts":[{"key":"x","on_topic":true,"match":"not-offered"},'
                        '{"key":"y","on_topic":true,"match":"real"}]}',
    )
    out, _ = dedupe.triage("secret", [
        {"key": "x", "text": "t", "near": [("real", "Real")]},
        {"key": "y", "text": "t", "near": [("real", "Real")]},
    ])
    assert out["x"].match is None and out["y"].match == "real"


def test_merged_fields_counts_confirmation_once():
    row = {"sources": [{"url": "a"}], "confirmed_count": 1, "verification": "single_source"}
    f = secrets_sync.merged_fields(row, {"url": "b"})
    assert f["confirmed_count"] == 2 and f["verification"] == "confirmed" and len(f["sources"]) == 2
    assert secrets_sync.merged_fields({"sources": [{"url": "b"}]}, {"url": "b"}) is None
    disputed = secrets_sync.merged_fields({"sources": [], "verification": "disputed"}, {"url": "b"})
    assert "verification" not in disputed  # curated disputes are never upgraded


def test_adoptable_news_row():
    index = {
        "tank-glitch": {"origin": "news", "source_key": None, "title": "Register a tank at Moses garage glitch"},
        "owned": {"origin": "news", "source_key": "x", "title": "Register a tank at Moses garage glitch"},
    }
    assert glitches_sync.adoptable_news_row("Tank registration glitch at Moses garage", index) == "tank-glitch"
    assert glitches_sync.adoptable_news_row("Infinite ammo trick", index) is None


def test_news_row_has_no_invented_steps():
    v = SimpleNamespace(name="Tailgate glitch", summary="One sentence.")
    r = glitches_sync.news_row({"title": "How to Do Tailgate Glitch - GameRant", "url": "https://gamerant.com/x"},
                               v, "tailgate-glitch", "2026-12-25", "now")
    assert r["steps"] == [] and r["origin"] == "news" and r["status"] == "reported"
    assert r["enriched_at"] == "now" and r["sources"][0]["site"] == "gamerant.com"


def test_check_counts():
    assert health.check_counts({"a": 0}, {}) and "0 items" in health.check_counts({"a": 0}, {})[0]
    assert health.check_counts({"a": 10}, {"a": 100})  # sharp drop
    assert not health.check_counts({"a": 95}, {"a": 100})
    assert not health.check_counts({"a": 5}, None)


def test_stale_jobs_and_repeat_guard():
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    stale = health.stale_jobs({"youtube": now - timedelta(hours=30), "digest": now - timedelta(hours=2), "ideas": None}, now)
    assert len(stale) == 1 and stale[0].startswith("youtube")
    p = ["x broke"]
    assert health.should_send(None, [], p, now)
    assert not health.should_send(now - timedelta(hours=2), p, p, now)       # same problem, too soon
    assert health.should_send(now - timedelta(hours=2), p, ["y broke"], now)  # new problem
    assert health.should_send(now - timedelta(hours=21), p, p, now)          # daily reminder
    assert not health.should_send(None, [], [], now)


def test_render_escapes():
    subject, body = health.render("Secrets", ["<b>bad</b>"])
    assert "Secrets" in subject and "&lt;b&gt;" in body
