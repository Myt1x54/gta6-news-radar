"""Second discovery sources: parsers + the shared "new / duplicate / off-topic" flow.

Secrets  <- GTA Scoop's easter-egg & secrets index (gtascoop.com, robots allow).
Glitches <- LeoniHub's tips page (new tricks) + glitch headlines in our own news feed.

Every candidate is judged ONCE (recorded in `discovery_seen`): the AI either
matches it to an existing entry (we add the new source to that entry, which
also raises its confirmation), marks it new (we add it), or rejects it.
"""

from __future__ import annotations

import re
from typing import Any, Callable
from urllib.parse import urljoin

from bs4 import BeautifulSoup

SCOOP_BASE = "https://gtascoop.com"
SCOOP_INDEX_URL = f"{SCOOP_BASE}/guides/gta-6-easter-eggs-and-secrets/"
TIPS_URL = "https://leonihub.com/en/tips/"
SCOOP_SECTIONS = {"Easter eggs": "reference", "Secrets": "secret"}

# News headlines that are probably about one specific glitch.
GLITCH_HEADLINE = re.compile(
    r"\b(glitch(?:es|ing)?|exploit|dupe|duplicat\w*|god ?mode|infinite money|unlimited money|"
    r"out of (?:bounds|the map)|under the map|soft-?lock)\b",
    re.I,
)

TRIAGE_BATCH = 20


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def parse_scoop_index(html: str) -> list[dict[str, Any]]:
    """Each h3 under the 'Easter eggs' / 'Secrets' h2 -> one candidate."""
    soup = BeautifulSoup(html, "html.parser")
    art = soup.select_one("main article.prose") or soup.find("article")
    if not art:
        return []
    out, section = [], None
    for h in art.find_all(["h2", "h3"]):
        if h.name == "h2":
            section = _clean(h.get_text())
            continue
        if section not in SCOOP_SECTIONS or not h.get("id"):
            continue
        paras, links = [], []
        for sib in h.find_next_siblings():
            if sib.name in ("h2", "h3"):
                break
            paras.append(_clean(sib.get_text(" ")))
            links += [urljoin(SCOOP_BASE, a["href"]) for a in sib.find_all("a", href=True)]
        guide = next((u for u in reversed(links) if "/guides/" in u), None)
        out.append({
            "key": f"scoop:{h['id']}",
            "title": _clean(h.get_text()),
            "category": SCOOP_SECTIONS[section],
            "text": " ".join(p for p in paras if p)[:1500],
            "url": f"{SCOOP_INDEX_URL}#{h['id']}",
            "guide_url": guide,
        })
    return out


def article_text(html: str, limit: int = 3500) -> str:
    """Readable main text of a GTA Scoop guide page (AI input only)."""
    soup = BeautifulSoup(html, "html.parser")
    art = soup.select_one("main article.prose") or soup.find("main") or soup
    for bad in art.find_all(["script", "style", "nav", "aside"]):
        bad.decompose()
    return _clean(art.get_text(" "))[:limit]


def parse_tips(html: str) -> list[dict[str, Any]]:
    """LeoniHub tips page: `main section[id] article[id]` like the glitch tracker."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for sec in soup.select("main section[id]"):
        for art in sec.find_all("article", id=True):
            h3 = art.find("h3")
            if not h3:
                continue
            out.append({
                "key": f"tips:{art['id']}",
                "title": _clean(h3.get_text()),
                "section": sec["id"],
                "text": _clean(art.get_text(" "))[:2500],
                "url": f"{TIPS_URL}#{art['id']}",
            })
    return out


def glitch_headlines(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for a in articles:
        title = a.get("title") or ""
        if not GLITCH_HEADLINE.search(title):
            continue
        out.append({
            "key": f"news:{a['url_hash'][:40]}",
            "title": _clean(title),
            "text": _clean(f"{title}. {a.get('snippet') or ''}")[:800],
            "url": a["url"],
            "published_at": a.get("published_at"),
        })
    return out


def source_site(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1) if m else ""


def triage_all(
    thing: str,
    candidates: list[dict[str, Any]],
    existing: list[tuple[str, str]],
    triage: Callable[[str, list[dict[str, Any]]], tuple[dict, int]],
    nearest: Callable[[str, str, list[tuple[str, str]]], list[tuple[str, str]]],
) -> tuple[dict[str, Any], int, str | None]:
    """Run AI triage in batches. Stops at the first failing batch (the rest are
    retried next run because they are not recorded as seen)."""
    verdicts: dict[str, Any] = {}
    calls = 0
    for i in range(0, len(candidates), TRIAGE_BATCH):
        batch = [
            {"key": c["key"], "text": f"{c['title']}. {c['text']}", "near": nearest(c["title"], c["text"], existing)}
            for c in candidates[i : i + TRIAGE_BATCH]
        ]
        try:
            out, n = triage(thing, batch)
        except Exception as exc:  # noqa: BLE001
            return verdicts, calls, f"{type(exc).__name__}: {exc}"[:300]
        calls += n
        verdicts.update(out)
    return verdicts, calls, None
