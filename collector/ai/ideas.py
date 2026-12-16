"""Channel idea planning: prompt, schema and AI call for the Ideas tab.

Turns "what's working on YouTube right now" + "what's in the news" into a batch
of long-form and Shorts ideas for the creator's channel. Same provider pattern as
enrich.py: Gemini first, Groq fallback, retry once on bad JSON, pydantic-validated.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from ai import providers
from ai.enrich import _strip_fences
from config import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL

# 14 ideas with outlines is ~3-4K tokens of JSON; reasoning models (Groq's
# gpt-oss) also spend tokens thinking, so leave plenty of room.
MAX_OUTPUT_TOKENS = 16000
OVERLOAD_RETRY_SECONDS = 8


class ChannelIdea(BaseModel):
    title: str
    hook: str = ""
    angle: str = ""
    outline: list[str] = Field(default_factory=list)
    why_now: str = ""
    potential: int = 5
    trend_refs: list[str] = Field(default_factory=list)
    story_refs: list[str] = Field(default_factory=list)

    @field_validator("potential", mode="before")
    @classmethod
    def _clamp_potential(cls, v):
        try:
            return max(0, min(10, int(round(float(v)))))
        except (TypeError, ValueError):
            return 5

    @field_validator("outline", "trend_refs", "story_refs", mode="before")
    @classmethod
    def _as_str_list(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return [str(x) for x in v if x is not None and str(x).strip()]


class IdeasBatch(BaseModel):
    long_form: list[ChannelIdea] = Field(default_factory=list)
    shorts: list[ChannelIdea] = Field(default_factory=list)


def system_prompt(n_long: int, n_short: int) -> str:
    return f"""You are the head of content strategy for a YouTube channel that covers \
Grand Theft Auto VI (GTA 6) news. You plan the channel's next uploads.

You receive: (1) GTA 6 long-form videos trending on YouTube in the last 48h and
(2) GTA 6 Shorts trending in the last 48h, both with views/hour (velocity);
(3) trending keywords; (4) the top-ranked GTA 6 news stories right now, each with
a ref like S3; (5) ideas already pitched recently, which you must NOT repeat;
(6) ideas the creator USED, SAVED or SKIPPED: lean toward what they use and save.

How to choose ideas:
- Demand: ride topics pulling views right now (high views/hour, covered by several
  channels). Momentum beats age.
- Gap: never clone a trending video. Find the angle those videos missed: a deeper
  breakdown, a comparison, a counter-take, the open question, "what this means".
- Freshness: prefer news from the last 24-48h. Evergreen ideas only when tied to a
  current hook.
- Honesty: label leaks and rumors as such in the title or hook ("leak", "rumor",
  "reportedly"). Never present a rumor as confirmed. No fabricated claims.
- Fit: an English-language GTA 6 news/analysis channel. Skip GTA 5 / GTA Online
  unless it ties to GTA 6. Non-English or mod/meme/roleplay videos in the trending
  lists are only loose topic hints, not proof that English viewers want that format.

Long-form (8-15 minute videos) need substance: breakdowns, everything-we-know,
evidence-based theories, comparisons, what-it-means analysis. Title at most 70
characters, includes "GTA 6", clear topic plus curiosity, search-friendly. hook =
what to say in the first 15 seconds. outline = 4-6 beats in order.

Shorts (60 seconds or less, vertical) are one punchy fact, reveal, reaction or
comparison. Title at most 50 characters. hook = the first 2 seconds, it must stop
the scroll. outline = 3-4 beats, including on-screen text cues.

potential (integer 0-10) = how likely it does well on this channel right now:
demand x freshness x gap x fit. Be honest; most ideas are not an 8+.
why_now = one sentence citing the specific signal (for example "Collector's Edition
videos are pulling 30K views/hour on several channels").
trend_refs = short strings: the trending video titles or keywords it rides.
story_refs = refs of the news stories it is based on, for example ["S2"].

Return ONLY valid JSON, no markdown:
{{"long_form": [IDEA, ...], "shorts": [IDEA, ...]}}
where IDEA = {{"title": "", "hook": "", "angle": "", "outline": ["", ""], "why_now": "",
"potential": 0, "trend_refs": [""], "story_refs": [""]}}
Give exactly {n_long} long_form ideas and {n_short} shorts ideas."""


def _video_line(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": v.get("title"),
        "channel": v.get("channel"),
        "views": v.get("views"),
        "views_per_hour": round(float(v.get("view_velocity") or 0)),
    }


def build_ideas_prompt(
    *,
    long_videos: list[dict[str, Any]],
    short_videos: list[dict[str, Any]],
    keywords: list[str],
    stories: list[dict[str, Any]],
    recent_titles: list[str],
    feedback: list[dict[str, Any]],
    n_long: int,
    n_short: int,
) -> tuple[str, str]:
    """Return (system, user). `stories` items must carry a `ref` (S1, S2, ...)."""
    payload = {
        "trending_long_form_videos": [_video_line(v) for v in long_videos],
        "trending_shorts": [_video_line(v) for v in short_videos],
        "trending_keywords": keywords,
        "top_news_stories": [
            {
                "ref": s["ref"],
                "headline": s.get("headline"),
                "summary": (s.get("summary") or "")[:400],
                "category": s.get("category"),
                "video_score": s.get("video_score"),
                "sources": s.get("source_count"),
            }
            for s in stories
        ],
        "already_pitched_recently_do_not_repeat": recent_titles,
        "creator_feedback": [
            {"status": f.get("status"), "kind": f.get("kind"), "title": f.get("title")}
            for f in feedback
        ],
    }
    user = "Plan the next uploads from these signals:\n" + json.dumps(
        payload, ensure_ascii=False, indent=1
    )
    return system_prompt(n_long, n_short), user


def parse_ideas(text: str) -> IdeasBatch:
    """Raises json.JSONDecodeError / pydantic.ValidationError on bad output."""
    return IdeasBatch.model_validate(json.loads(_strip_fences(text)))


def generate_ideas(system: str, user: str) -> tuple[IdeasBatch, str, int]:
    """Call Gemini (Groq fallback), retry once on bad JSON.
    Returns (batch, model_used, ai_calls). Raises RuntimeError if all fail."""
    tries: list[tuple[str, str]] = []
    if GEMINI_API_KEY:
        tries.append(("gemini", GEMINI_MODEL))
    if GROQ_API_KEY:
        tries.append(("groq", GROQ_MODEL))
    if not tries:
        raise RuntimeError("No AI provider configured (set GEMINI_API_KEY or GROQ_API_KEY).")

    calls = 0
    last_err: Exception | None = None
    for provider, model in tries:
        call = providers.call_gemini if provider == "gemini" else providers.call_groq
        for attempt in range(2):
            try:
                calls += 1
                raw = call(system, user, model, temperature=0.8, max_tokens=MAX_OUTPUT_TOKENS)
                batch = parse_ideas(raw)
                if not batch.long_form and not batch.shorts:
                    raise ValueError("empty ideas batch")
                return batch, f"{provider}:{model}", calls
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_err = exc  # bad/truncated JSON -> retry once
                continue
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt == 0 and providers.is_overloaded(exc):
                    time.sleep(OVERLOAD_RETRY_SECONDS)  # busy: wait, retry same provider
                    continue
                break  # auth / other error -> next provider
    raise RuntimeError(f"Idea generation failed on all providers: {last_err}")
