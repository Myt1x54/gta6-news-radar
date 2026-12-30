"""Source health checks + warning emails.

Jobs call `check_counts` / `report` with what went wrong; this sends ONE email
per job when something breaks, and won't repeat the same warning within
WARN_REPEAT_HOURS. `watchdog` (called from the 10-minute collect run) catches
jobs that silently stopped running at all.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone
from typing import Any

import db
from config import ALERT_TO, DASHBOARD_URL

WARN_REPEAT_HOURS = 20
DROP_RATIO = 0.6          # warn if a source returns < 60% of last time's items

# job -> max hours between successful runs before we call it stalled
STALE_HOURS = {"secrets": 48, "glitches": 48, "youtube": 12, "digest": 30, "ideas": 30, "yt_glitch": 36, "yt_secret": 60, "yt_trick": 60}


def check_counts(counts: dict[str, int], previous: dict[str, int] | None) -> list[str]:
    """Problems from item counts: zero results, or a sharp drop vs last run."""
    problems = []
    for name, n in counts.items():
        before = (previous or {}).get(name)
        if n == 0:
            problems.append(f"{name}: returned 0 items (site down or page layout changed)")
        elif before and n < before * DROP_RATIO:
            problems.append(f"{name}: only {n} items, down from {before} last time (layout change?)")
    return problems


def stale_jobs(last_runs: dict[str, datetime | None], now: datetime) -> list[str]:
    out = []
    for job, hours in STALE_HOURS.items():
        last = last_runs.get(job)
        if last is None:
            continue  # never ran yet (e.g. not set up) - nothing to compare
        age = now - last
        if age > timedelta(hours=hours):
            out.append(f"{job}: hasn't run for {age.total_seconds() / 3600:.0f} h (expected every {hours} h or less)")
    return out


def _last_warning(client, job: str) -> tuple[datetime | None, list[str]]:
    resp = (
        client.table("runs").select("started_at,errors").eq("job", "warning")
        .filter("errors->>for_job", "eq", job).order("started_at", desc=True).limit(1).execute()
    )
    if not resp.data:
        return None, []
    row = resp.data[0]
    return db._parse_ts(row["started_at"]), (row.get("errors") or {}).get("problems", [])


def should_send(last_at: datetime | None, last_problems: list[str], problems: list[str], now: datetime) -> bool:
    if not problems:
        return False
    if last_at is None or now - last_at >= timedelta(hours=WARN_REPEAT_HOURS):
        return True
    return sorted(problems) != sorted(last_problems)  # something new broke


def render(job: str, problems: list[str]) -> tuple[str, str]:
    subject = f"⚠ GTA 6 Radar: {job} source problem"
    items = "".join(f"<li style='margin:6px 0'>{html.escape(p)}</li>" for p in problems)
    body = (
        "<div style='font-family:system-ui,sans-serif;max-width:560px'>"
        f"<h2 style='margin:0 0 8px'>Something needs a look: {html.escape(job)}</h2>"
        "<p style='color:#444'>The dashboard keeps showing what it already has, but new finds "
        "or status changes won't come in until this is fixed.</p>"
        f"<ul>{items}</ul>"
        "<p style='color:#666;font-size:13px'>Check the latest run in GitHub Actions. If a site "
        "changed its layout, the parser needs updating. You'll get this at most once a day "
        "unless a new problem appears.</p>"
        f"<p><a href='{html.escape(DASHBOARD_URL)}'>Open the dashboard</a></p></div>"
    )
    return subject, body


def report(client, job: str, problems: list[str]) -> bool:
    """Email a warning for `job` if needed. Never raises. Returns True if sent."""
    try:
        from emailer.sender import email_configured, send_email

        now = datetime.now(timezone.utc)
        last_at, last_problems = _last_warning(client, job)
        if not should_send(last_at, last_problems, problems, now):
            return False
        settings = db.get_settings(client)
        if settings.get("email_enabled") is False or not email_configured() or not ALERT_TO:
            print(f"health[{job}]: {len(problems)} problem(s), email off/unconfigured: {problems}")
            return False
        subject, body = render(job, problems)
        send_email(ALERT_TO, subject, body)
        client.table("runs").insert({
            "job": "warning", "finished_at": now.isoformat(),
            "errors": {"for_job": job, "problems": problems},
        }).execute()
        print(f"health[{job}]: warning email sent ({len(problems)} problem(s))")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"health[{job}]: could not send warning: {type(exc).__name__}: {exc}")
        return False


def watchdog(client) -> None:
    """Called every 10 minutes from run.py: warn if a daily/periodic job stopped."""
    try:
        now = datetime.now(timezone.utc)
        last = {job: db.get_last_run(client, job) for job in STALE_HOURS}
        problems = stale_jobs(last, now)
        if problems:
            report(client, "scheduled jobs", problems)
    except Exception as exc:  # noqa: BLE001
        print(f"watchdog failed: {type(exc).__name__}: {exc}")


def previous_counts(client, job: str) -> dict[str, Any]:
    resp = client.table("runs").select("errors").eq("job", job).order("started_at", desc=True).limit(10).execute()
    for row in resp.data or []:
        counts = (row.get("errors") or {}).get("counts")
        if counts:
            return counts
    return {}
