"""AI enrichment for the Secrets tab.

Turns a source entry (title + raw what/where/how text) into our own concise
write-up: summary, ordered steps, reward, structured requirements, and whether
it is paranormal/scary. The model must only restate facts from the input and
leave unknowns empty — it never invents locations, times or codes.
Same provider pattern as ideas.py: Gemini first, Groq fallback, validated JSON.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from ai import providers
from ai.enrich import _strip_fences
from config import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL

MAX_OUTPUT_TOKENS = 16000
OVERLOAD_RETRY_SECONDS = 8
RAW_CHARS = 1400  # per raw field sent to the model


class Requirements(BaseModel):
    time: str | None = None          # e.g. "2 AM - 4 AM", "night", "around midday"
    chapter: str | None = None       # e.g. "Chapter 2+", "after the prologue"
    character: str | None = None     # "Jason", "Lucia" or "either"
    alone: bool | None = None        # must be alone / no partner
    vehicle: str | None = None       # e.g. "boat or helicopter"
    weather: str | None = None
    items: list[str] = Field(default_factory=list)   # things to bring / codes needed
    other: list[str] = Field(default_factory=list)   # any other condition

    @field_validator("items", "other", mode="before")
    @classmethod
    def _as_list(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        return [str(x) for x in v if x is not None and str(x).strip()]

    @field_validator("time", "chapter", "character", "vehicle", "weather", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return None if s.lower() in ("", "none", "null", "n/a", "unknown", "any", "anytime") else s


class SecretEnrichment(BaseModel):
    slug: str
    summary: str = ""
    steps: list[str] = Field(default_factory=list)
    reward: str | None = None
    requirements: Requirements = Field(default_factory=Requirements)
    is_paranormal: bool = False
    scare_level: int = 0

    @field_validator("scare_level", mode="before")
    @classmethod
    def _clamp(cls, v):
        try:
            return max(0, min(3, int(v)))
        except (TypeError, ValueError):
            return 0

    @field_validator("steps", mode="before")
    @classmethod
    def _steps_list(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return [str(x) for x in v if x is not None and str(x).strip()]

    @field_validator("reward", mode="before")
    @classmethod
    def _reward_none(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return None if s.lower() in ("", "none", "null", "nothing", "no reward", "n/a") else s


class EnrichmentList(BaseModel):
    entries: list[SecretEnrichment] = Field(default_factory=list)


SYSTEM_PROMPT = """You write the Secrets guide for a private GTA 6 (Grand Theft Auto VI) \
dashboard. For each entry you get a title and raw notes (what it is, where, how to \
trigger it). Rewrite them in your OWN words, short and practical.

Strict rules:
- Use ONLY facts present in that entry's notes. Never add places, times, codes, rewards
  or steps that are not in the notes. If something is unknown, leave it null/empty.
- Do not copy sentences from the notes; restate them plainly.
- Keep codes, numbers, names and in-game place names exactly as written.

For each entry return:
- slug: echo it exactly.
- summary: 1-2 sentences: what it is and why it is interesting.
- steps: ordered, imperative steps to find or trigger it (3-8 short steps). Empty if
  the notes give no steps.
- reward: what you get, or null.
- requirements: time (time of day/window), chapter (story progress needed),
  character (Jason / Lucia / either), alone (true if you must be alone, false if a
  partner can come, null if not stated), vehicle (needed to reach it), weather, items
  (things to bring, codes), other (any other condition). null/[] when not stated.
- is_paranormal: true ONLY for supernatural, cryptid, alien/UFO, ghost, demon, horror,
  haunted, occult or genuinely creepy/scary content (including creepy serial-killer
  mysteries). False for ordinary references, cameos, vehicles, collectibles.
- scare_level: 0 none, 1 eerie, 2 creepy, 3 terrifying/horror.

Return ONLY JSON: {"entries": [{...}, ...]} with one object per input entry."""


def build_user_prompt(items: list[dict[str, Any]]) -> str:
    payload = [
        {
            "slug": it["slug"],
            "title": it.get("title"),
            "category": it.get("category"),
            "what_it_is": (it.get("raw_what") or "")[:RAW_CHARS],
            "where": (it.get("raw_where") or "")[:RAW_CHARS],
            "how_to": (it.get("raw_how") or "")[:RAW_CHARS],
        }
        for it in items
    ]
    return "Entries:\n" + json.dumps(payload, ensure_ascii=False, indent=1)


def parse_enrichments(text: str) -> EnrichmentList:
    return EnrichmentList.model_validate(json.loads(_strip_fences(text)))


def enrich_secrets(items: list[dict[str, Any]]) -> tuple[dict[str, SecretEnrichment], str, int]:
    """Enrich a batch. Returns ({slug: enrichment}, model_used, ai_calls)."""
    if not items:
        return {}, "", 0
    tries: list[tuple[str, str]] = []
    if GEMINI_API_KEY:
        tries.append(("gemini", GEMINI_MODEL))
    if GROQ_API_KEY:
        tries.append(("groq", GROQ_MODEL))
    if not tries:
        raise RuntimeError("No AI provider configured (set GEMINI_API_KEY or GROQ_API_KEY).")

    user = build_user_prompt(items)
    wanted = {it["slug"] for it in items}
    calls = 0
    last_err: Exception | None = None
    for provider, model in tries:
        call = providers.call_gemini if provider == "gemini" else providers.call_groq
        for attempt in range(2):
            try:
                calls += 1
                raw = call(SYSTEM_PROMPT, user, model, temperature=0.2, max_tokens=MAX_OUTPUT_TOKENS)
                parsed = parse_enrichments(raw)
                out = {e.slug: e for e in parsed.entries if e.slug in wanted}
                if not out:
                    raise ValueError("no usable entries in AI output")
                return out, f"{provider}:{model}", calls
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_err = exc
                continue
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt == 0 and providers.is_overloaded(exc):
                    time.sleep(OVERLOAD_RETRY_SECONDS)
                    continue
                break
    raise RuntimeError(f"Secrets enrichment failed on all providers: {last_err}")
