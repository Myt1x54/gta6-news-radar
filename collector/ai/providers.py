"""Low-level AI provider calls. Each returns raw response text (expected JSON).

Imports of the provider SDKs are lazy so the rest of the collector and the unit
tests don't require them installed.
"""

from __future__ import annotations

from config import GEMINI_API_KEY, GROQ_API_KEY


def call_gemini(
    system: str,
    user: str,
    model: str,
    temperature: float = 0.7,
    max_tokens: int | None = None,
) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_API_KEY)
    resp = client.models.generate_content(
        model=model,
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            temperature=temperature,
            max_output_tokens=max_tokens,
        ),
    )
    return resp.text or ""


def call_groq(
    system: str,
    user: str,
    model: str,
    temperature: float = 0.7,
    max_tokens: int | None = None,
) -> str:
    from groq import Groq

    client = Groq(api_key=GROQ_API_KEY)
    kwargs = {}
    if max_tokens:
        kwargs["max_tokens"] = max_tokens  # groq SDK 0.11 has no max_completion_tokens
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
        temperature=temperature,
        **kwargs,
    )
    return resp.choices[0].message.content or ""


def is_overloaded(exc: Exception) -> bool:
    """Transient 'busy' errors worth one retry after a short pause."""
    text = str(exc).lower()
    return any(k in text for k in ("503", "unavailable", "overloaded", "high demand", "429"))
