from glitches_source import parse_tracker, status_from_state, parse_tested_date
from glitches_sync import (
    CURATED_FILE,
    curated_row,
    load_curated,
    new_tracker_row,
    slugify,
    tracker_update,
)

# Synthetic page in the tracker's layout (not a copy of its content).
HTML = """
<main>
 <section id="money-glitches">
  <article id="foo">
   <h3>Foo glitch</h3><span class="status-badge">Several sources</span>
   <dl><div><dt>State</dt><dd>Works — tested by Outlet on 12/21/2026</dd></div>
       <div><dt>Effect</dt><dd>Doubles a bag</dd></div></dl>
   <div class="max-w-prose"><ol><li>Step one.</li><li>Step two.</li></ol><p>A note.</p></div>
   <a href="#src-1">[1]</a>
  </article>
 </section>
 <section id="closed">
  <article id="bar"><h3>Bar glitch</h3><span class="status-badge">Several sources</span>
   <dl><div><dt>State</dt><dd>Fixed by update 01.003.001</dd></div></dl></article>
 </section>
 <section id="fake">
  <article id="baz"><h3>Baz claim</h3><span class="status-badge">Contradicted</span></article>
 </section>
 <section id="bugs">
  <article id="qux"><h3>Qux bug</h3><dl><div><dt>State</dt><dd>Not fixed</dd></div></dl></article>
 </section>
 <section id="questions"><article id="ignored"><h3>Q</h3></article></section>
 <ol><li id="src-1"><a href="https://example.com/a">Example source</a></li></ol>
</main>
"""


def test_parse_tracker():
    items = {i["key"]: i for i in parse_tracker(HTML)}
    assert set(items) == {"foo", "bar", "baz", "qux"}
    foo = items["foo"]
    assert foo["status"] == "works" and foo["confidence"] == "several"
    assert foo["last_tested"] == "2026-12-21"
    assert foo["steps"] == ["Step one.", "Step two."]
    assert foo["effect"] == "Doubles a bag"
    assert foo["sources"] == [{"url": "https://example.com/a", "title": "Example source"}]
    assert items["bar"]["status"] == "patched"
    assert items["baz"]["status"] == "fake" and items["baz"]["confidence"] == "contradicted"
    assert items["qux"]["kind"] == "bug" and items["qux"]["status"] == "bug_open"


def test_status_mapping():
    assert status_from_state("glitch", "Works according to several outlets", None) == "works"
    assert status_from_state("glitch", "Reported by one outlet", None) == "reported"
    assert status_from_state("glitch", "Patched in 1.004", None) == "patched"
    assert status_from_state("bug", "Fixed by update 01.003.000", "Official") == "bug_fixed"
    assert status_from_state("bug", "Not fixed, but easy to work around", None) == "bug_open"
    assert parse_tested_date("tested on 1/5/2027") == "2027-01-05"
    assert parse_tested_date(None) is None


def test_tracker_update_detects_status_change():
    item = {"status": "patched", "state": "Fixed", "confidence": "several",
            "last_tested": None, "sources": [{"url": "https://x"}]}
    fields = tracker_update(item, {"status": "works", "sources": []}, "2026-12-25T00:00:00Z")
    assert fields["status"] == "patched" and fields["status_changed_at"]
    same = tracker_update(item, {"status": "patched", "sources": fields["sources"]}, "t")
    assert "status" not in same and "sources" not in same


def test_curated_row_respects_tracker_status():
    entry = {"slug": "a", "title": "A", "status": "works", "status_note": "x", "summary": "s"}
    assert curated_row(entry, None)["status"] == "works"
    owned = curated_row(entry, {"source_key": "k"})
    assert "status" not in owned and "status_note" not in owned and owned["summary"] == "s"


def test_new_tracker_row():
    item = parse_tracker(HTML)[0]
    row = new_tracker_row(item, "2026-12-25")
    assert row["slug"] == slugify("Foo glitch") == "foo-glitch"
    assert row["origin"] == "tracker" and row["enriched_at"] is None and "Step one." in row["raw_text"]


def test_curated_file_is_valid():
    entries = load_curated(CURATED_FILE)
    assert len(entries) >= 100
    slugs = [e["slug"] for e in entries]
    assert len(slugs) == len(set(slugs))
    kinds = {"glitch", "cheat", "trick", "bug", "fake"}
    statuses = {"works", "reported", "patched", "fake", "bug_fixed", "bug_open", "official"}
    for e in entries:
        assert e["kind"] in kinds and e["status"] in statuses, e["slug"]
        assert e["title"] and e["sources"], e["slug"]
        if e["kind"] == "cheat":
            assert e["code"] and e["status"] == "official"
    assert sum(e["kind"] == "cheat" for e in entries) == 61
