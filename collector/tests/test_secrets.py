import json
from datetime import datetime, timedelta, timezone

from ai.secrets import parse_enrichments
from secrets_source import parse_egg_page, parse_sitemap, slug_from_url
from secrets_sync import (
    build_images,
    curated_fields,
    merge_sources,
    needs_fetch,
    should_sync,
    to_row,
    youtube_id,
)

# Synthetic page mirroring everyeasteregg.com's egg layout (not a copy of one).
EGG_HTML = """<html><head>
<script type="application/ld+json">{"@type":"Article","datePublished":"2026-12-02T02:23:44+00:00","dateModified":"2026-12-12T09:03:18+00:00"}</script>
</head><body><main id="main">
<p class="crumbs"><a href="../#all">Easter eggs</a><a href="../region/kelly-county">Kelly County</a></p>
<div class="egg-head"><div>
  <h1>Test Ghost Barn</h1>
  <p class="quick"><b>Where:</b> A red barn north of the Test Motel. <a class="jump" href="#how">How to get there</a></p>
  <div class="tags"><a class="tag tag--lead" href="../category/secret">Secrets</a>
  <span class="tag tag--answer">Confirmed by 3 outlets</span></div>
</div>
<div class="banner crt"><img src="../img/t/abc123.webp" alt="Where Test Ghost Barn is"></div></div>
<div class="facts"><div>
 <section class="fact"><h2>What it is</h2><p>A barn where a ghost appears.</p><p>No reward.</p></section>
 <section class="fact"><h2>Where to find Test Ghost Barn in GTA 6</h2><p>North of the Test Motel.</p>
   <p class="muted">Region: Kelly County.</p><p class="muted">On the map at <a href="../place/test-motel">Test Motel</a>.</p>
   <script>addEventListener('load',function(){const cfg={}, marks=[{"big": true, "label": "Test Ghost Barn", "x": 310.5, "y": 420.25}, {"label": "Other", "x": 1, "y": 2}], ll=(x,y)=>[-y,x];});</script>
 </section>
 <section class="fact" id="how"><h2>How to find it</h2><p>Go after 2 AM, alone.</p><p>Enter the barn.</p></section>
</div>
<aside class="well side"><h2>Sources</h2><ul>
 <li><a href="https://www.youtube.com/watch?v=dQw4w9WgXcQ" rel="nofollow">YouTube</a><span>Ghost barn found</span></li>
 <li><a href="https://example.com/ghost-barn" rel="nofollow">example.com</a><span>Ghost barn guide</span></li>
</ul><p class="muted">Summary written by Every Easter Egg from the sources above. First listed 02 Dec 2026, last updated 12 Dec 2026.</p></aside>
</div>
<section class="section"><div class="cards"><article class="card"><img src="../img/t/OTHER.webp"></article></div></section>
</main></body></html>"""

URL = "https://everyeasteregg.com/egg/test-ghost-barn"


def test_parse_egg_page_fields():
    p = parse_egg_page(EGG_HTML, URL)
    assert p["slug"] == "test-ghost-barn"
    assert p["title"] == "Test Ghost Barn"
    assert p["category"] == "secret"
    assert p["confirmed_count"] == 3
    assert p["region"] == "kelly-county"
    assert p["place"] == "Test Motel"
    assert p["where_short"] == "A red barn north of the Test Motel."
    assert p["map_x"] == 310.5 and p["map_y"] == 420.25   # the "big" mark, not others
    assert p["map_image"] == "https://everyeasteregg.com/img/t/abc123.webp"  # not related-card image
    assert "Region:" not in p["where_long"]                 # muted meta lines skipped
    assert p["how_to"].startswith("Go after 2 AM")
    assert [s["site"] for s in p["sources"]] == ["YouTube", "example.com"]
    assert p["first_listed"] == "2026-12-02" and p["last_updated"] == "2026-12-12"


def test_parse_non_egg_page_returns_none():
    assert parse_egg_page("<html><main><h1>About</h1></main></html>", URL) is None


def test_parse_sitemap_only_english_eggs():
    xml = (
        "<urlset><url><loc>https://everyeasteregg.com/egg/a</loc><lastmod>2026-12-17</lastmod></url>"
        "<url><loc>https://everyeasteregg.com/es/egg/a</loc></url>"
        "<url><loc>https://everyeasteregg.com/place/x</loc></url></urlset>"
    )
    assert parse_sitemap(xml) == [("https://everyeasteregg.com/egg/a", "2026-12-17")]
    assert slug_from_url("https://everyeasteregg.com/egg/a/") == "a"


def test_needs_fetch():
    assert needs_fetch(None, "2026-12-01")                                   # new
    assert needs_fetch({"source_modified": "2026-12-01"}, "2026-12-05")      # changed
    assert not needs_fetch({"source_modified": "2026-12-05"}, "2026-12-05")  # same
    assert not needs_fetch({"source_modified": "2026-12-05"}, None)


def test_youtube_id_and_images():
    assert youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://youtu.be/dQw4w9WgXcQ?t=30") == "dQw4w9WgXcQ"
    assert youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://example.com") is None
    imgs = build_images(parse_egg_page(EGG_HTML, URL))
    assert [i["kind"] for i in imgs] == ["map", "photo"]
    assert imgs[1]["url"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    assert "CC BY 4.0" in imgs[0]["credit"]


def test_to_row_verification_and_reset():
    row = to_row(parse_egg_page(EGG_HTML, URL), "2026-12-12")
    assert row["verification"] == "confirmed"          # 3 outlets
    assert row["enriched_at"] is None                  # changed page -> re-enrich
    assert row["sources"][0]["site"] == "everyeasteregg.com"
    assert "user_status" not in row                    # never overwrite the checklist
    assert row["raw_how"].startswith("Go after 2 AM")


def test_infer_region_majority_and_abstain():
    from secrets_sync import fill_regions, infer_region

    pool = [(100, 100, "vice-city"), (102, 101, "vice-city"), (99, 98, "vice-city"),
            (300, 300, "grassrivers"), (301, 302, "grassrivers")]
    assert infer_region(101, 100, pool) == "vice-city"
    assert infer_region(900, 900, pool) is None          # nobody nearby -> abstain
    assert infer_region(None, None, pool) is None
    rows = [{"region": None, "map_x": 101, "map_y": 99}, {"region": "ambrosia", "map_x": 1, "map_y": 1}]
    assert fill_regions(rows, pool) == 1
    assert rows[0]["region"] == "vice-city" and rows[0]["region_inferred"] is True
    assert rows[1]["region_inferred"] is False              # source label kept as-is


def test_should_sync_gate():
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    assert should_sync(None, now)
    assert not should_sync(now - timedelta(hours=2), now)
    assert should_sync(now - timedelta(hours=30), now)
    assert should_sync(now, now, force=True)


def test_merge_sources_and_curated_fields():
    merged = merge_sources([{"url": "a"}], [{"url": "a"}, {"url": "b"}])
    assert [s["url"] for s in merged] == ["a", "b"]
    f = curated_fields({"slug": "x", "is_paranormal": True, "verification": "disputed", "junk": 1})
    assert f == {"is_paranormal": True, "verification": "disputed"}


def test_parse_enrichments_normalizes():
    raw = json.dumps({"entries": [{
        "slug": "test-ghost-barn",
        "summary": "A ghost haunts a barn.",
        "steps": "Go at night",
        "reward": "none",
        "requirements": {"time": "after 2 AM", "chapter": "unknown", "alone": True, "items": "torch"},
        "is_paranormal": True,
        "scare_level": 9,
    }]})
    e = parse_enrichments("```json\n" + raw + "\n```").entries[0]
    assert e.steps == ["Go at night"]
    assert e.reward is None
    assert e.requirements.chapter is None
    assert e.requirements.items == ["torch"]
    assert e.scare_level == 3


def test_curated_file_is_valid():
    from secrets_sync import CURATED_FILE, load_curated, curated_fields
    from ai.secrets import Requirements

    entries = load_curated(CURATED_FILE)
    assert entries, "curated file missing or empty"
    slugs = [e["slug"] for e in entries]
    assert len(slugs) == len(set(slugs)), "duplicate curated slugs"
    for e in entries:
        f = curated_fields(e)
        if "verification" in f:
            assert f["verification"] in {"confirmed", "single_source", "disputed", "rumour"}
        if "scare_level" in f:
            assert 0 <= f["scare_level"] <= 3
        if "title" in e:  # standalone entry: must be complete enough to show
            assert e["summary"] and e["steps"] and e["sources"]
            Requirements(**e["requirements"])
