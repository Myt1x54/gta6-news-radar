"use client";

import Link from "next/link";
import FoundToggle from "./FoundToggle";
import { STATUS, CONFIDENCE, categoryLabel, codeArrows, shortDate } from "@/lib/glitches";
import { requirementChips } from "@/lib/secrets";
import type { GlitchListItem, GlitchUserStatus } from "@/lib/types";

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

  return (
    <article
      className={`flex h-full flex-col overflow-hidden rounded-xl border bg-zinc-900/50 transition-colors ${
        tried ? "border-emerald-500/30" : "border-zinc-800 hover:border-zinc-700"
      }`}
    >
      {/* Colour bar + status: the first thing you need to know */}
      <div className={`h-1 ${st.bar}`} aria-hidden="true" />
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
          <Link href={href} className="inline-flex min-h-11 items-center px-2 text-sm text-emerald-400 hover:text-emerald-300">
            How to<span aria-hidden="true"> →</span>
            <span className="sr-only"> do {glitch.title}</span>
          </Link>
        </div>
      </div>
    </article>
  );
}
