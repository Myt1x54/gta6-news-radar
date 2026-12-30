"""AI for YouTube glitch videos.

1. `classify_comments`  — read a video's recent comments (text in, labels out):
   does it work, fail, got patched, is it fake? Gemini -> Groq fallback.
2. `watch_video`        — Gemini watches the public video from its YouTube URL
   (free-tier preview, 8 h of video/day) and writes down WHERE the glitch is,
   WHEN in the video the spot is shown, and the steps with timestamps.
   Groq can't watch video, so there is no fallback: it retries next run.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from ai import providers
from ai.secrets import Requirements
from config import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL

GEMINI_REST = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
WATCH_MAX_SECONDS = 900      # only the first 15 min of a video is watched
WATCH_FPS = 0.5              # one frame every 2 s is enough to read the map/signs
COMMENT_LABELS = ("works", "fails", "patched", "fake", "partial", "question", "other", "bot")
REGIONS = ("vice-city", "leonida-keys", "grassrivers", "port-gellhorn", "ambrosia", "mount-kalaga")


# ---------------------------------------------------------------------------
# comments
# ---------------------------------------------------------------------------
class CommentLabel(BaseModel):
    i: int
    label: str = "other"
    platform: str | None = None   # "ps5" | "xbox" | "pc" if the comment says

    @field_validator("label", mode="before")
    @classmethod
    def _label(cls, v):
        v = str(v or "other").lower().strip()
        return v if v in COMMENT_LABELS else "other"


class CommentReport(BaseModel):
    labels: list[CommentLabel] = Field(default_factory=list)
    platform_notes: str | None = None
    location_clues: str | None = None   # where commenters say it is, if they do
    summary: str | None = None
    creator_sells: bool = False          # creator advertises cash / saves / accounts


COMMENTS_SYSTEM = """You read YouTube comments under a GTA 6 glitch video and
report, for each comment, what it says about the glitch. Labels:
- works: the commenter did it and it worked for them ("worked", "got 2m").
- fails: they tried and it did not work, or it no longer works.
- patched: says Rockstar fixed/patched it.
- fake: calls the video fake, clickbait, edited or a scam.
- partial: worked only partly or with a limit (e.g. "capped at $325k").
- question: asks how/where, no result.
- bot: generic praise that reads like a bot or paid comment ("I'm not a bot,
  this works wonders", "W glitch", copy-paste hype) — do NOT count it as works.
- other: anything else (jokes, off-topic, other languages with no result).
Only label "works" when the person clearly says it worked FOR THEM.
Also return: platform_notes (one short sentence if several people say it fails or
works on a specific console, else null), location_clues (where commenters say
the spot is, only if they name it, else null), summary (1-2 sentences in your own
words: does it seem to work right now?), creator_sells (true if comments by the
CREATOR advertise selling cash, saves, accounts or money drops).
Return JSON only: {"labels":[{"i":0,"label":"works","platform":null}],
"platform_notes":null,"location_clues":null,"summary":"...","creator_sells":false}"""


def build_comments_prompt(title: str, comments: list[dict[str, Any]]) -> str:
    lines = [f"VIDEO: {title}", "COMMENTS (i | days ago | by creator? | text):"]
    for i, c in enumerate(comments):
        lines.append(f"{i} | {c['age_days']} | {'CREATOR' if c.get('by_creator') else '-'} | {c['text'][:300]}")
    return "\n".join(lines)


def classify_comments(title: str, comments: list[dict[str, Any]]) -> tuple[CommentReport, int]:
    if not comments:
        return CommentReport(), 0
    tries = []
    if GEMINI_API_KEY:
        tries.append((providers.call_gemini, GEMINI_MODEL))
    if GROQ_API_KEY:
        tries.append((providers.call_groq, GROQ_MODEL))
    if not tries:
        raise RuntimeError("No AI provider configured.")
    user = build_comments_prompt(title, comments)
    calls, last = 0, None
    for call, model in tries:
        for attempt in range(2):
            try:
                calls += 1
                raw = call(COMMENTS_SYSTEM, user, model, temperature=0.1, max_tokens=6000)
                report = CommentReport.model_validate(json.loads(raw))
                report.labels = [lb for lb in report.labels if 0 <= lb.i < len(comments)]
                return report, calls
            except (json.JSONDecodeError, ValidationError) as exc:
                last = exc
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt == 0 and providers.is_overloaded(exc):
                    time.sleep(8)
                    continue
                break
    raise RuntimeError(f"comment classification failed: {last}")


# ---------------------------------------------------------------------------
# watching the video
# ---------------------------------------------------------------------------
class Step(BaseModel):
    at_s: int | None = None
    text: str


class VideoAnalysis(BaseModel):
    is_glitch_video: bool = True       # shows a real GTA 6 glitch being done
    works_in_video: bool | None = None # the video actually shows it succeeding
    name: str | None = None            # short clear name of the glitch
    summary: str | None = None
    effect: str | None = None
    place: str | None = None           # named spot, e.g. "Soda store on Ocean Drive"
    region: str | None = None
    location_how: str | None = None    # how to get there / landmarks
    location_at_s: int | None = None   # second where the spot is shown or named
    location_confidence: str = "low"   # high = named on screen/said; low = guessed
    steps: list[Step] = Field(default_factory=list)
    requirements: Requirements = Field(default_factory=Requirements)
    platforms: str | None = None
    warning: str | None = None

    @field_validator("region", mode="before")
    @classmethod
    def _region(cls, v):
        v = (str(v).lower().strip().replace(" ", "-") if v else None)
        return v if v in REGIONS else None

    @field_validator("location_confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        return "high" if str(v).lower() == "high" else "low"

    @field_validator("steps", mode="before")
    @classmethod
    def _steps(cls, v):
        out = []
        for s in v or []:
            out.append({"text": s} if isinstance(s, str) else s)
        return out[:12]


WATCH_PROMPT = """Watch this GTA 6 glitch video and write down how to do it,
in your own words. The viewer's biggest problem is WHERE: be precise about the
location. Use names shown on screen (map, minimap, signs, mission names) or said
by the narrator; describe landmarks if no name is given.
Return JSON only:
{{"is_glitch_video": true/false (false if it is news, a compilation of many
   unrelated things, GTA Online/GTA 5, a mod menu, or never shows a glitch),
 "works_in_video": true/false/null (does the video show it actually succeeding),
 "name": "short clear name (max 8 words)",
 "summary": "1-2 sentences: what the glitch is",
 "effect": "what you get, e.g. 'duplicates a stash bag ($70k per loop)'",
 "place": "the exact spot (shop/building/street/landmark) or null",
 "region": one of {regions} or null,
 "location_how": "how to get there / what to look for, or null",
 "location_at_s": seconds into the video where the spot is shown or named, or null,
 "location_confidence": "high" if the place is named on screen or said, else "low",
 "steps": [{{"at_s": seconds, "text": "one action"}}],  (3-10 steps, in order)
 "requirements": {{"chapter": null, "character": null, "time": null, "vehicle": null,
   "weather": null, "alone": null, "items": [], "other": []}},
 "platforms": "consoles shown or mentioned, or null",
 "warning": "save first / risk of losing money / softlock, or null"}}
Never invent a place: if it is not visible or said, use null.
Video title: {title}
Commenters' location hints (may be wrong): {hints}"""


def build_watch_body(video_id: str, title: str, duration_s: int | None, hints: str | None) -> dict[str, Any]:
    meta: dict[str, Any] = {"fps": WATCH_FPS}
    if duration_s and duration_s > WATCH_MAX_SECONDS:
        meta["endOffset"] = f"{WATCH_MAX_SECONDS}s"
    return {
        "contents": [{
            "role": "user",
            "parts": [
                {"fileData": {"fileUri": f"https://www.youtube.com/watch?v={video_id}"}, "videoMetadata": meta},
                {"text": WATCH_PROMPT.format(regions=", ".join(REGIONS), title=title, hints=hints or "none")},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 4000,
            "mediaResolution": "MEDIA_RESOLUTION_LOW",
        },
    }


def parse_watch_response(payload: dict[str, Any]) -> VideoAnalysis:
    parts = ((payload.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text:
        raise ValueError(f"empty response ({(payload.get('candidates') or [{}])[0].get('finishReason')})")
    data = json.loads(text)
    return VideoAnalysis.model_validate(data[0] if isinstance(data, list) else data)


def watch_video(http: httpx.Client, video_id: str, title: str, duration_s: int | None,
                hints: str | None = None) -> tuple[VideoAnalysis, str]:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing (video watching needs Gemini).")
    body = build_watch_body(video_id, title, duration_s, hints)
    last: Exception | None = None
    for attempt in range(2):
        try:
            resp = http.post(GEMINI_REST.format(model=GEMINI_MODEL),
                             headers={"x-goog-api-key": GEMINI_API_KEY}, json=body, timeout=240)
            if resp.status_code in (429, 500, 503) and attempt == 0:
                time.sleep(10)
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            return parse_watch_response(resp.json()), f"gemini:{GEMINI_MODEL}"
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last = exc
        except httpx.HTTPError as exc:
            last = exc
    raise RuntimeError(f"video watch failed: {last}")


# ---------------------------------------------------------------------------
# compilations: one video, many easter eggs / tips, each with a timestamp
# ---------------------------------------------------------------------------
COMPILATION_MAX_SECONDS = 1800   # first 30 min
COMPILATION_FPS = 0.25


class Item(BaseModel):
    name: str
    start_s: int | None = None
    summary: str | None = None
    place: str | None = None
    region: str | None = None
    location_how: str | None = None
    location_at_s: int | None = None
    location_confidence: str = "low"
    steps: list[Step] = Field(default_factory=list)
    requirements: Requirements = Field(default_factory=Requirements)
    is_paranormal: bool | None = None

    _region = field_validator("region", mode="before")(VideoAnalysis._region.__func__)
    _conf = field_validator("location_confidence", mode="before")(VideoAnalysis._conf.__func__)
    _steps = field_validator("steps", mode="before")(VideoAnalysis._steps.__func__)


class Compilation(BaseModel):
    relevant: bool = True
    items: list[Item] = Field(default_factory=list)

    @field_validator("items", mode="before")
    @classmethod
    def _cap(cls, v):
        return (v or [])[:40]


TOPIC_WORDS = {
    "secret": ("GTA 6 easter egg, secret, hidden location or paranormal/scary event",
               "what happens and how to trigger it (time of day, weather, character, chapter)"),
    "trick": ("GTA 6 gameplay tip, trick or hidden mechanic",
              "what it does and exactly how to do it (buttons, where, when)"),
}

TOPIC_EXTRA = {
    "secret": "",
    "trick": ("A set of closely related moves (e.g. several combat combos, all the parkour moves) is ONE item "
              "with one step per move. Give a place ONLY if the trick needs that specific spot; where the video "
              "happens to be filmed is not a place (use null)."),
}

COMPILATION_PROMPT = """Watch this GTA 6 video and list EVERY distinct {what} it shows
(a single-topic video gives one item). Write in your own words. The viewer's main
problem is WHERE: give the exact spot using names shown on screen (map, minimap,
signs) or said by the narrator, else describe landmarks. Never invent a place.
{extra}
Return JSON only:
{{"relevant": true/false (false if it is not about GTA 6 {short}),
 "items": [{{
   "name": "short clear name (max 8 words)",
   "start_s": seconds where the video starts covering it,
   "summary": "1-2 sentences: {focus}",
   "place": "exact spot or null", "region": one of {regions} or null,
   "location_how": "how to get there / landmarks, or null",
   "location_at_s": seconds where the spot is shown or named, or null,
   "location_confidence": "high" if named on screen/said, else "low",
   "steps": [{{"at_s": seconds, "text": "one action"}}],
   "requirements": {{"time": null, "weather": null, "chapter": null, "character": null,
     "vehicle": null, "alone": null, "items": [], "other": []}},
   "is_paranormal": true/false/null}}]}}
Video title: {title}"""


def build_compilation_body(video_id: str, title: str, duration_s: int | None, topic: str) -> dict[str, Any]:
    what, focus = TOPIC_WORDS[topic]
    meta: dict[str, Any] = {"fps": COMPILATION_FPS}
    if duration_s and duration_s > COMPILATION_MAX_SECONDS:
        meta["endOffset"] = f"{COMPILATION_MAX_SECONDS}s"
    short = "easter eggs or secrets" if topic == "secret" else "gameplay tips or tricks"
    return {
        "contents": [{"role": "user", "parts": [
            {"fileData": {"fileUri": f"https://www.youtube.com/watch?v={video_id}"}, "videoMetadata": meta},
            {"text": COMPILATION_PROMPT.format(what=what, short=short, focus=focus, extra=TOPIC_EXTRA[topic],
                                               regions=", ".join(REGIONS), title=title)},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                             "maxOutputTokens": 12000, "mediaResolution": "MEDIA_RESOLUTION_LOW"},
    }


def _gemini_video(http: httpx.Client, body: dict[str, Any]) -> dict[str, Any]:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing (video watching needs Gemini).")
    last: Exception | None = None
    for attempt in range(2):
        try:
            resp = http.post(GEMINI_REST.format(model=GEMINI_MODEL),
                             headers={"x-goog-api-key": GEMINI_API_KEY}, json=body, timeout=300)
            if resp.status_code in (429, 500, 503) and attempt == 0:
                time.sleep(30 if resp.status_code == 429 else 10)  # 429 = per-minute token limit
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            return resp.json()
        except httpx.HTTPError as exc:
            last = exc
    raise RuntimeError(f"video request failed: {last}")


def parse_compilation(payload: dict[str, Any]) -> Compilation:
    parts = ((payload.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text:
        raise ValueError(f"empty response ({(payload.get('candidates') or [{}])[0].get('finishReason')})")
    data = json.loads(text)
    if isinstance(data, list):
        data = {"items": data}
    return Compilation.model_validate(data)


def watch_compilation(http: httpx.Client, video_id: str, title: str, duration_s: int | None,
                      topic: str) -> tuple[Compilation, str]:
    body = build_compilation_body(video_id, title, duration_s, topic)
    for attempt in range(2):
        try:
            return parse_compilation(_gemini_video(http, body)), f"gemini:{GEMINI_MODEL}"
        except (json.JSONDecodeError, ValidationError, ValueError):
            if attempt:
                raise
    raise RuntimeError("unreachable")
