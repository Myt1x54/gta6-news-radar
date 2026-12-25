"""AI write-ups for NEW glitches found by the daily tracker check.

Curated entries are written by hand; this only covers glitches that appear on
the tracker after that, so the page never shows the source's own wording.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from ai import providers
from ai.secrets import Requirements
from config import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL

MAX_OUTPUT_TOKENS = 8000
OVERLOAD_RETRY_SECONDS = 8

CATEGORIES = ("money", "vehicles", "weapons", "combat", "invincibility", "relationship",
              "access", "camera", "performance", "progression", "other")


class GlitchEnrichment(BaseModel):
    key: str
    summary: str = ""
    effect: str | None = None
    steps: list[str] = Field(default_factory=list)
    warning: str | None = None
    category: str = "other"
    requirements: Requirements = Field(default_factory=Requirements)

    @field_validator("category", mode="before")
    @classmethod
    def _cat(cls, v):
        v = str(v or "other").strip().lower()
        return v if v in CATEGORIES else "other"


class GlitchList(BaseModel):
    entries: list[GlitchEnrichment] = Field(default_factory=list)


SYSTEM_PROMPT = f"""You write the Glitches & Tricks guide for a private GTA 6 dashboard.
For each entry you get raw notes about one glitch, bug or debunked claim. Rewrite
them in your OWN words: short, practical, controller-friendly.

Strict rules:
- Use ONLY facts in that entry's notes. Never invent steps, places, amounts or dates.
- Keep button names (L1 / LB, Circle / B, ...), place names and numbers exactly.
- summary: 1-2 sentences, what it does. effect: what the player gets, or null.
- steps: numbered actions in order (empty list if the notes give none).
- warning: risks/caveats (save first, can get stuck, limits) or null.
- category: one of {", ".join(CATEGORIES)}.
- requirements: time, chapter, character ("Jason", "Lucia", "both" or "either"),
  alone (true/false/null), vehicle, weather, items (things to bring), other.

Return JSON only: {{"entries": [{{"key": ..., "summary": ..., "effect": ...,
"steps": [...], "warning": ..., "category": ..., "requirements": {{...}}}}]}}"""


def build_user_prompt(items: list[dict[str, Any]]) -> str:
    return "\n\n".join(f"### key: {it['key']}\n{it['raw_text']}" for it in items)


def parse_glitches(raw: str) -> GlitchList:
    data = json.loads(raw)
    if isinstance(data, list):
        data = {"entries": data}
    return GlitchList.model_validate(data)


def enrich_glitches(items: list[dict[str, Any]]) -> tuple[dict[str, GlitchEnrichment], str, int]:
    """Returns ({key: enrichment}, model_used, ai_calls)."""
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
    wanted = {it["key"] for it in items}
    calls = 0
    last_err: Exception | None = None
    for provider, model in tries:
        call = providers.call_gemini if provider == "gemini" else providers.call_groq
        for attempt in range(2):
            try:
                calls += 1
                raw = call(SYSTEM_PROMPT, user, model, temperature=0.2, max_tokens=MAX_OUTPUT_TOKENS)
                out = {e.key: e for e in parse_glitches(raw).entries if e.key in wanted}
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
    raise RuntimeError(f"Glitch enrichment failed on all providers: {last_err}")
