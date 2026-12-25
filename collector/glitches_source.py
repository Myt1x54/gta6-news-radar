"""Parse the LeoniHub GTA 6 glitch tracker (leonihub.com/en/glitches/).

robots.txt allows crawling. We read it once a day only to learn each glitch's
*current state* (works / patched / ...) and to spot new entries. Their wording
is kept as AI input only; the dashboard shows our own write-up.
"""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

TRACKER_URL = "https://leonihub.com/en/glitches/"

# tracker section id -> our kind
SECTION_KIND = {
    "money-glitches": "glitch",
    "other-glitches": "glitch",
    "closed": "glitch",
    "fake": "fake",
    "bugs": "bug",
}

_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def status_from_state(kind: str, state: str | None, badge: str | None) -> str:
    """Map the tracker's free-text 'State' to our status enum."""
    s = (state or "").lower()
    if kind == "fake" or (badge or "").lower() == "contradicted":
        return "fake"
    if kind == "bug":
        return "bug_open" if "not fixed" in s else ("bug_fixed" if "fixed" in s else "bug_open")
    if "fixed" in s or "patched" in s or "closed" in s or "no longer" in s:
        return "patched"
    if s.startswith("works"):
        return "works"
    return "reported"


def confidence_from_badge(badge: str | None) -> str:
    b = (badge or "").lower()
    if "several" in b:
        return "several"
    if "official" in b:
        return "official"
    if "contradicted" in b:
        return "contradicted"
    return "single"


def parse_tested_date(state: str | None) -> str | None:
    m = _DATE.search(state or "")
    if not m:
        return None
    mm, dd, yyyy = m.groups()
    return f"{yyyy}-{int(mm):02d}-{int(dd):02d}"


def parse_tracker(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    refs: dict[str, dict[str, str]] = {}
    for li in soup.select('li[id^="src-"]'):
        a = li.find("a", href=True)
        if a and a["href"].startswith("http"):
            refs[li["id"]] = {"url": a["href"], "title": a.get_text(" ", strip=True)}

    items: list[dict[str, Any]] = []
    for section in soup.select("main section[id]"):
        kind = SECTION_KIND.get(section["id"])
        if not kind:
            continue
        for art in section.find_all("article", id=True):
            h3 = art.find("h3")
            if not h3:
                continue
            badge_el = art.select_one(".status-badge")
            badge = badge_el.get_text(" ", strip=True) if badge_el else None
            fields: dict[str, str] = {}
            for dt in art.find_all("dt"):
                dd = dt.find_next_sibling("dd")
                if dd:
                    fields[dt.get_text(strip=True)] = dd.get_text(" ", strip=True)
            body = art.select_one("div.max-w-prose") or art
            steps = [li.get_text(" ", strip=True) for li in body.find_all("li")]
            paras = [p.get_text(" ", strip=True) for p in body.find_all("p")]
            sources = []
            for a in art.find_all("a", href=True):
                ref = refs.get(a["href"].lstrip("#"))
                if ref and ref not in sources:
                    sources.append(ref)
            state = fields.get("State")
            items.append(
                {
                    "key": art["id"],
                    "section": section["id"],
                    "kind": kind,
                    "title": h3.get_text(" ", strip=True),
                    "badge": badge,
                    "state": state,
                    "effect": fields.get("Effect"),
                    "needs": fields.get("You need"),
                    "steps": steps,
                    "notes": paras,
                    "sources": sources,
                    "status": status_from_state(kind, state, badge),
                    "confidence": confidence_from_badge(badge),
                    "last_tested": parse_tested_date(state),
                }
            )
    return items


def raw_text(item: dict[str, Any]) -> str:
    """Flatten an item for the AI prompt."""
    parts = [f"Title: {item['title']}", f"State: {item.get('state') or '-'}"]
    if item.get("effect"):
        parts.append(f"Effect: {item['effect']}")
    if item.get("needs"):
        parts.append(f"You need: {item['needs']}")
    if item.get("steps"):
        parts.append("Steps: " + " | ".join(item["steps"]))
    if item.get("notes"):
        parts.append("Notes: " + " ".join(item["notes"]))
    return "\n".join(parts)[:4000]
