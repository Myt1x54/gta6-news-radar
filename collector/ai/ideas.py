"""Channel idea planning: prompt, schema and AI call for the Ideas tab.

Plans GAMEPLAY entertainment videos (challenges, side activities, stunts,
experiments...) in the classic GTA YouTube formats, from what GTA gameplay is
trending on YouTube right now. News is deliberately excluded — the Feed tab
covers news. Same provider pattern as enrich.py: Gemini first, Groq fallback,
retry on bad JSON / overload, pydantic-validated.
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

CATEGORIES = [
    "challenge",
    "side_activity",
    "stunt",
    "experiment",
    "comparison",
    "showcase",
    "roleplay",
    "other",
]


class ChannelIdea(BaseModel):
    title: str
    category: str = "other"
    hook: str = ""
    angle: str = ""
    outline: list[str] = Field(default_factory=list)
    why_now: str = ""
    potential: int = 5
    trend_refs: list[str] = Field(default_factory=list)

    @field_validator("potential", mode="before")
    @classmethod
    def _clamp_potential(cls, v):
        try:
            return max(0, min(10, int(round(float(v)))))
        except (TypeError, ValueError):
            return 5

    @field_validator("category", mode="before")
    @classmethod
    def _known_category(cls, v):
        v = str(v or "").strip().lower().replace(" ", "_").replace("-", "_")
        return v if v in CATEGORIES else "other"

    @field_validator("outline", "trend_refs", mode="before")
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


def system_prompt(game: str, n_long: int, n_short: int) -> str:
    return f"""You are the content strategist for an English-language YouTube gaming channel \
that makes {game} GAMEPLAY entertainment videos: the classic formats that made GTA 5 \
YouTube huge.

Never pitch news, leaks, trailers, release dates, rumors, sales figures or industry
talk. A separate part of the channel covers news. Every idea must be something the
creator plays and films in {game}.

Formats that work (use them, remix them, combine them):
- Challenges with a clear rule and a win/lose condition: drift challenges, no-damage
  runs, survive a 5-star wanted level, only-one-car/weapon, speedruns, budget builds,
  escape-the-cops, "don't touch the ground".
- Side activities: street races, stunt jumps, golf, tennis, darts, hunting, fishing,
  car meets, nightlife, jobs, collectibles, businesses and properties.
- Stunts and physics: ragdoll, crashes, ramps, huge falls, vehicle vs vehicle.
- Experiments and myth-busting: "what happens if...", testing NPC/police reactions,
  hidden mechanics, breaking the game's systems.
- Comparisons and tests: fastest car, top speed, cheapest vs most expensive, ranking
  every X.
- Showcases: car builds and customization, garages, outfits, hidden locations.
- Light roleplay: "24 hours as a cop / taxi driver", "living like a millionaire".

You receive: {game} gameplay long videos and Shorts trending on YouTube in the last
48h (views/hour = demand), keywords pulled from them, ideas already pitched (never
repeat them) and the creator's USED / SAVED / SKIPPED ideas (lean toward used/saved,
away from skipped).

How to choose:
- Demand: build on the formats and topics pulling the most views per hour right now.
- Twist: never clone a trending video. Add the twist that makes it new: a new rule,
  higher stakes, two trends combined, a series angle, a head-to-head.
- Feasibility: one creator must be able to film it in the base game in a session or
  two. No mods unless the title says so. Don't claim a feature exists if unsure;
  frame it as a test instead ("Can you...?", "I tried...").
- Fit: non-English or roleplay-server videos in the trending lists are loose hints only.

Long-form (8-15 minutes): escalating structure with a payoff. Title at most 70
characters and includes "{game}". hook = what to say/show in the first 15 seconds.
outline = 4-6 beats (rules/setup, attempts, escalation, climax, result).

Shorts (60 seconds or less, vertical): one clip-worthy moment with an instant visual
payoff, ideally loopable. Title at most 50 characters. hook = the first 2 seconds,
must stop the scroll. outline = 3-4 beats including on-screen text cues.

category = one of: {", ".join(CATEGORIES)}.
potential (integer 0-10) = demand x novelty x feasibility x fit. Spread the scores
so the best picks stand out: at most 2 ideas in the whole batch may score 9 or 10,
and most ideas should land between 5 and 7.
why_now = one sentence citing the trend signal (for example "Drift Shorts are pulling
150K views/hour").
trend_refs = short strings: the trending video titles or keywords it builds on.

Return ONLY valid JSON, no markdown:
{{"long_form": [IDEA, ...], "shorts": [IDEA, ...]}}
where IDEA = {{"title": "", "category": "", "hook": "", "angle": "", "outline": ["", ""],
"why_now": "", "potential": 0, "trend_refs": [""]}}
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
    game: str,
    long_videos: list[dict[str, Any]],
    short_videos: list[dict[str, Any]],
    keywords: list[str],
    recent_titles: list[str],
    feedback: list[dict[str, Any]],
    n_long: int,
    n_short: int,
) -> tuple[str, str]:
    """Return (system, user)."""
    payload = {
        "trending_long_gameplay_videos": [_video_line(v) for v in long_videos],
        "trending_gameplay_shorts": [_video_line(v) for v in short_videos],
        "trending_keywords": keywords,
        "already_pitched_recently_do_not_repeat": recent_titles,
        "creator_feedback": [
            {"status": f.get("status"), "kind": f.get("kind"), "title": f.get("title")}
            for f in feedback
        ],
    }
    user = "Plan the next gameplay uploads from these signals:\n" + json.dumps(
        payload, ensure_ascii=False, indent=1
    )
    return system_prompt(game, n_long, n_short), user


def parse_ideas(text: str) -> IdeasBatch:
    """Raises json.JSONDecodeError / pydantic.ValidationError on bad output."""
    return IdeasBatch.model_validate(json.loads(_strip_fences(text)))


def generate_ideas(system: str, user: str) -> tuple[IdeasBatch, str, int]:
    """Call Gemini (Groq fallback), retry once on bad JSON or overload.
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
                raw = call(system, user, model, temperature=0.9, max_tokens=MAX_OUTPUT_TOKENS)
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
