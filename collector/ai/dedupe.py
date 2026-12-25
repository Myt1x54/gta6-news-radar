"""AI triage for discovery sources: is a candidate new, already listed, or off-topic?

Used by the Secrets (GTA Scoop index) and Glitches (news headlines) second
sources, so the same find isn't added twice under a different name.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ai import providers
from config import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL

MAX_OUTPUT_TOKENS = 6000
OVERLOAD_RETRY_SECONDS = 8


class Verdict(BaseModel):
    key: str
    on_topic: bool = False          # is it really a <thing> at all?
    match: str | None = None        # slug of an existing entry it duplicates
    name: str | None = None         # clean short name if new
    summary: str | None = None      # one sentence, own words, only from the candidate text


class VerdictList(BaseModel):
    verdicts: list[Verdict] = Field(default_factory=list)


def build_prompt(thing: str, candidates: list[dict[str, Any]]) -> tuple[str, str]:
    system = f"""You de-duplicate a GTA 6 {thing} database.
For each candidate you get its text and a short list of EXISTING entries (slug: title).
Decide:
- on_topic: true only if the candidate describes a specific GTA 6 {thing}
  (not general news, reviews, listicles of many things, or a different game).
- match: the slug of the existing entry that describes the SAME thing, else null.
  Same thing = same event/place/method even if named differently. When unsure, null.
- name: if on_topic and no match, a short clear name (max 8 words), else null.
- summary: if on_topic and no match, ONE sentence in your own words using only facts
  in the candidate text, else null.
Return JSON only: {{"verdicts": [{{"key": ..., "on_topic": ..., "match": ..., "name": ..., "summary": ...}}]}}"""
    parts = []
    for c in candidates:
        existing = "\n".join(f"  - {slug}: {title}" for slug, title in c["near"])
        parts.append(f"### key: {c['key']}\n{c['text'][:1500]}\nEXISTING:\n{existing or '  (none)'}")
    return system, "\n\n".join(parts)


def triage(thing: str, candidates: list[dict[str, Any]]) -> tuple[dict[str, Verdict], int]:
    """candidates: [{key, text, near: [(slug, title), ...]}] -> ({key: Verdict}, ai_calls).
    A `match` not among that candidate's `near` slugs is discarded (no hallucinated merges)."""
    if not candidates:
        return {}, 0
    tries = []
    if GEMINI_API_KEY:
        tries.append((providers.call_gemini, GEMINI_MODEL))
    if GROQ_API_KEY:
        tries.append((providers.call_groq, GROQ_MODEL))
    if not tries:
        raise RuntimeError("No AI provider configured.")
    system, user = build_prompt(thing, candidates)
    allowed = {c["key"]: {s for s, _ in c["near"]} for c in candidates}
    calls = 0
    last: Exception | None = None
    for call, model in tries:
        for attempt in range(2):
            try:
                calls += 1
                raw = call(system, user, model, temperature=0.1, max_tokens=MAX_OUTPUT_TOKENS)
                data = json.loads(raw)
                parsed = VerdictList.model_validate(data if isinstance(data, dict) else {"verdicts": data})
                out = {}
                for v in parsed.verdicts:
                    if v.key not in allowed:
                        continue
                    if v.match and v.match not in allowed[v.key]:
                        v.match = None
                    out[v.key] = v
                if not out:
                    raise ValueError("no verdicts")
                return out, calls
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last = exc
                continue
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt == 0 and providers.is_overloaded(exc):
                    time.sleep(OVERLOAD_RETRY_SECONDS)
                    continue
                break
    raise RuntimeError(f"Dedupe triage failed on all providers: {last}")


def nearest(text: str, existing: list[tuple[str, str]], k: int = 8) -> list[tuple[str, str]]:
    """Top-k existing (slug, title) by fuzzy similarity, as the AI's shortlist."""
    from rapidfuzz import fuzz, process

    if not existing:
        return []
    titles = [t for _, t in existing]
    hits = process.extract(text, titles, scorer=fuzz.token_set_ratio, limit=k)
    return [existing[i] for _, _, i in hits]
