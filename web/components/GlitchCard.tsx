"use client";

import Link from "next/link";
import FoundToggle from "./FoundToggle";
import { STATUS, CONFIDENCE, bestVideo, categoryLabel, codeArrows, shortDate } from "@/lib/glitches";
import { VERDICT, clock, compactViews, locatedOf, youtubeUrl } from "@/lib/videos";
import { regionLabel, requirementChips } from "@/lib/secrets";
import type { CommentVerdict, GlitchListItem, GlitchUserStatus } from "@/lib/types";

/** Comment check at a glance: icon + words + the evidence count. */
export function VerdictBadge({
  verdict,
  works,
  fails,
  className = "",
}: {
  verdict: CommentVerdict;
  works?: number;
  fails?: number;
  className?: string;
}) {
  const v = VERDICT[verdict] ?? VERDICT.unknown;
  const evidence =
    works != null && fails != null && works + fails > 0 ? ` · ${works} ✓ / ${fails} ✕ this week` : "";
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-medium ${v.style} ${className}`}>
      <span aria-hidden="true">💬 {v.icon}</span>
      {v.short}
      {evidence && <span className="font-normal opacity-80">{evidence}</span>}
    </span>
  );
}

/** D-pad sequence as big arrow keys, readable at a glance and to screen readers. */
export function CheatCode({ code, size = "sm" }: { code: string; size?: "sm" | "lg" }) {
  const keys = codeArrows(code);
  const box = size === "lg" ? "h-10 w-10 text-xl" : "h-7 w-7 text-sm";
  return (
    <p className="flex flex-wrap items-center gap-1" aria-label={`D-pad code: ${code}`}>
      {keys.map((k, i) => (
        <kbd
          key={i}
          aria-hidden="true"
          className={`flex ${box} items-center justify-center rounded-md border border-zinc-600 bg-zinc-800 font-mono text-zinc-100 shadow-[inset_0_-2px_0_rgba(0,0,0,0.4)]`}
        >
          {k}
        </kbd>
      ))}
    </p>
  );
}

export function StatusBadge({ status, className = "" }: { status: GlitchListItem["status"]; className?: string }) {
  const s = STATUS[status] ?? STATUS.reported;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-medium ${s.style} ${className}`} title={s.help}>
      <span aria-hidden="true">{s.icon}</span>
      {s.label}
    </span>
  );
}

export default function GlitchCard({
  glitch,
  onStatusChange,
}: {
  glitch: GlitchListItem;
  onStatusChange: (slug: string, next: GlitchUserStatus) => void;
}) {
  const st = STATUS[glitch.status] ?? STATUS.reported;
  const chips = requirementChips(glitch.requirements).slice(0, 3);
  const href = `/glitches/${glitch.slug}`;
  const tried = glitch.user_status === "tried";
  const dead = glitch.status === "patched" || glitch.status === "fake";
  const tested = shortDate(glitch.last_tested);
  const video = bestVideo(glitch);
  const located = locatedOf(glitch.videos);
  const place = glitch.place ?? located?.place ?? null;
  const at = clock(located?.location_at_s);
  const where = place ? [place, glitch.region ? regionLabel(glitch.region) : null].filter(Boolean).join(" · ") : null;

  return (
    <article
      className={`flex h-full flex-col overflow-hidden rounded-xl border bg-zinc-900/50 transition-colors ${
        tried ? "border-emerald-500/30" : "border-zinc-800 hover:border-zinc-700"
      }`}
    >
      {/* Colour bar + status: the first thing you need to know */}
      <div className={`h-1 ${st.bar}`} aria-hidden="true" />
      {video?.thumbnail_url && (
        <Link href={href} className="group relative block aspect-video overflow-hidden bg-zinc-950" tabIndex={-1} aria-hidden="true">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={video.thumbnail_url}
            alt=""
            loading="lazy"
            className={`h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02] motion-reduce:transition-none ${dead ? "opacity-50 grayscale" : ""}`}
          />
          <span className="absolute inset-0 flex items-center justify-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-black/70 text-lg text-white">▶</span>
          </span>
          <span className="absolute bottom-1.5 right-1.5 rounded bg-black/75 px-1.5 py-0.5 text-[11px] text-zinc-100">
            {compactViews(video.views)} views{video.duration_s ? ` · ${clock(video.duration_s)}` : ""}
          </span>
        </Link>
      )}
      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <StatusBadge status={glitch.status} />
          <span className="rounded-full border border-zinc-700 px-2 py-0.5 text-zinc-300">
            {categoryLabel(glitch.category)}
          </span>
          {glitch.kind !== "cheat" && (
            <span className="text-zinc-500">{CONFIDENCE[glitch.confidence] ?? ""}</span>
          )}
        </div>

        <h3 className={`text-base font-semibold leading-snug ${dead ? "text-zinc-400" : ""}`}>
          <Link href={href} className="text-zinc-100 hover:text-emerald-300 focus-visible:underline">
            {glitch.title.replace(/^Cheat: /, "")}
          </Link>
        </h3>

        {glitch.code && <CheatCode code={glitch.code} />}

        {glitch.kind === "glitch" && (
          <p className={`text-sm ${where ? "font-medium text-zinc-100" : "text-zinc-400"}`}>
            <span aria-hidden="true">📍 </span>
            <span className="sr-only">Location: </span>
            {where ?? (video ? "Location: shown in the video" : "Location not confirmed yet")}
            {where && at && <span className="font-normal text-zinc-400"> (shown at {at})</span>}
          </p>
        )}

        {video && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <VerdictBadge verdict={video.verdict} works={video.works_7d} fails={video.fails_7d + video.patched_7d} />
            {video.scam_risk && (
              <span className="rounded-full border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-rose-300">
                <span aria-hidden="true">⚠ </span>Creator sells cash/saves
              </span>
            )}
          </div>
        )}

        {glitch.effect && (
          <p className="text-sm text-zinc-200">
            <span aria-hidden="true">🎯 </span>
            <span className="sr-only">Effect: </span>
            {glitch.effect}
          </p>
        )}
        {glitch.summary && <p className="line-clamp-3 text-sm text-zinc-400">{glitch.summary}</p>}

        {chips.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="What you need">
            {chips.map((c, i) => (
              <li key={i} title={c.label} className="max-w-full truncate rounded-md bg-zinc-800 px-2 py-1 text-xs text-zinc-200">
                <span aria-hidden="true">{c.icon} </span>
                <span className="sr-only">{c.label}</span>
                <span aria-hidden="true">{c.text}</span>
              </li>
            ))}
          </ul>
        )}

        {tested && glitch.status === "works" && (
          <p className="text-xs text-emerald-400/80">Last tested {tested}</p>
        )}

        <div className="mt-auto flex items-center justify-between gap-2 pt-2">
          <FoundToggle<GlitchUserStatus>
            slug={glitch.slug}
            status={glitch.user_status}
            table="glitches"
            onValue="tried"
            offValue="todo"
            onLabel="Tried ✓"
            offLabel="Mark tried"
            onChange={(next) => onStatusChange(glitch.slug, next)}
          />
          {video && (
            <a
              href={youtubeUrl(located ?? video)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center px-2 text-sm text-zinc-300 hover:text-white"
            >
              <span aria-hidden="true">▶ </span>YouTube<span className="sr-only"> video for {glitch.title} (opens in a new tab)</span>
            </a>
          )}
          <Link href={href} className="inline-flex min-h-11 items-center px-2 text-sm text-emerald-400 hover:text-emerald-300">
            How to<span aria-hidden="true"> →</span>
            <span className="sr-only"> do {glitch.title}</span>
          </Link>
        </div>
      </div>
    </article>
  );
}
