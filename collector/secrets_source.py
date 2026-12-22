"""Parse GTA 6 easter-egg pages from everyeasteregg.com (the Secrets tab's backbone).

Why this source: it is the largest aggregator (~500 entries), every entry cites
the outlets/creators that reported it, pages carry clean structured data, and its
robots.txt allows crawling with an explicit `ai-input=yes` content signal. We
store the facts (where / how / requirements), credit and link every entry, and
rewrite descriptions in our own words during AI enrichment instead of copying
their summaries.

Parsing is pure (HTML in, dict out) so it is unit-tested with saved pages.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

BASE = "https://everyeasteregg.com/"
SITEMAP_URL = BASE + "sitemap.xml"
EGG_PREFIX = BASE + "egg/"

_URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.S)
_LOC = re.compile(r"<loc>([^<]+)</loc>")
_LASTMOD = re.compile(r"<lastmod>([^<]+)</lastmod>")
_CONFIRMED = re.compile(r"(\d+)\s+(?:outlets?|sources?)", re.I)
_MARKS = re.compile(r"marks=(\[.*?\])\s*,\s*ll=", re.S)
_DATES = re.compile(r"First listed (\d{1,2} \w{3} \d{4})(?:, last updated (\d{1,2} \w{3} \d{4}))?")


def parse_sitemap(xml: str) -> list[tuple[str, str | None]]:
    """English /egg/ page URLs with their lastmod date (YYYY-MM-DD)."""
    out: list[tuple[str, str | None]] = []
    for block in _URL_BLOCK.findall(xml):
        loc = _LOC.search(block)
        if not loc or not loc.group(1).startswith(EGG_PREFIX):
            continue
        lm = _LASTMOD.search(block)
        out.append((loc.group(1).strip(), lm.group(1).strip() if lm else None))
    return out


def slug_from_url(url: str) -> str:
    return urlparse(url).path.rstrip("/").split("/")[-1]


def _section_text(section) -> str:
    """Paragraph text of a <section class="fact">, skipping 'muted' meta lines."""
    paras = [
        p.get_text(" ", strip=True)
        for p in section.find_all("p")
        if "muted" not in (p.get("class") or [])
    ]
    return "\n\n".join(t for t in paras if t)


def _parse_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%d %b %Y").date().isoformat()
    except ValueError:
        return None


def _jsonld(soup) -> list[dict[str, Any]]:
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        out.extend(data if isinstance(data, list) else [data])
    return out


def parse_egg_page(html: str, url: str) -> dict[str, Any] | None:
    """Extract one easter egg's facts. Returns None if the page isn't an egg."""
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main")
    head = main.find("div", class_="egg-head") if main else None
    if not head or not head.find("h1"):
        return None

    title = head.find("h1").get_text(" ", strip=True)

    lead = head.find("a", class_="tag--lead")
    category = lead["href"].rstrip("/").split("/")[-1] if lead and lead.get("href") else "other"

    confirmed = 1
    answer = head.find(class_="tag--answer")
    if answer:
        m = _CONFIRMED.search(answer.get_text(" ", strip=True))
        if m:
            confirmed = int(m.group(1))

    crumbs = main.find("p", class_="crumbs")
    region = None
    if crumbs:
        reg = crumbs.find("a", href=re.compile(r"region/"))
        if reg:
            region = reg["href"].rstrip("/").split("/")[-1]

    quick = head.find("p", class_="quick")
    where_short = None
    if quick:
        jump = quick.find("a", class_="jump")
        if jump:
            jump.extract()
        b = quick.find("b")
        if b:
            b.extract()
        where_short = quick.get_text(" ", strip=True) or None

    banner = head.find("div", class_="banner")
    map_image = None
    if banner and banner.find("img") and banner.find("img").get("src"):
        map_image = urljoin(url, banner.find("img")["src"])

    what = where_long = how = ""
    place = None
    for sec in main.find_all("section", class_="fact"):
        h2 = sec.find("h2")
        heading = h2.get_text(" ", strip=True).lower() if h2 else ""
        if heading.startswith("what it is"):
            what = _section_text(sec)
        elif heading.startswith("where to find"):
            where_long = _section_text(sec)
            pl = sec.find("a", href=re.compile(r"place/"))
            if pl:
                place = pl.get_text(" ", strip=True)
        elif sec.get("id") == "how" or heading.startswith("how to"):
            how = _section_text(sec)

    map_x = map_y = None
    m = _MARKS.search(html)
    if m:
        try:
            marks = json.loads(m.group(1))
            big = next((k for k in marks if k.get("big")), marks[0] if marks else None)
            if big:
                map_x, map_y = float(big["x"]), float(big["y"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            pass

    sources: list[dict[str, str]] = []
    aside = main.find("aside")
    if aside:
        for li in aside.find_all("li"):
            a = li.find("a", href=True)
            if not a or not a["href"].startswith("http"):
                continue
            label = li.find("span")
            sources.append(
                {
                    "url": a["href"],
                    "site": a.get_text(" ", strip=True),
                    "title": label.get_text(" ", strip=True) if label else "",
                }
            )

    first_listed = last_updated = None
    meta_text = aside.get_text(" ", strip=True) if aside else ""
    dm = _DATES.search(meta_text)
    if dm:
        first_listed = _parse_date(dm.group(1))
        last_updated = _parse_date(dm.group(2)) or first_listed
    for item in _jsonld(soup):
        if item.get("@type") == "Article":
            first_listed = first_listed or (item.get("datePublished") or "")[:10] or None
            last_updated = (item.get("dateModified") or "")[:10] or last_updated

    return {
        "slug": slug_from_url(url),
        "source_url": url,
        "title": title,
        "category": category,
        "confirmed_count": confirmed,
        "region": region,
        "place": place,
        "where_short": where_short,
        "where_long": where_long or where_short,
        "what_it_is": what,
        "how_to": how,
        "map_x": map_x,
        "map_y": map_y,
        "map_image": map_image,
        "sources": sources,
        "first_listed": first_listed,
        "last_updated": last_updated,
    }
