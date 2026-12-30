"use client";

import Link from "next/link";
import FoundToggle from "./FoundToggle";
import { CATEGORY_LABEL, VERIFICATION, locationText, requirementChips } from "@/lib/secrets";
import { bestOf, clock, compactViews, locatedOf, youtubeUrl } from "@/lib/videos";
import type { SecretListItem, SecretStatus } from "@/lib/types";

export function ScareMeter({ level }: { level: number | null }) {
  const n = Math.max(0, Math.min(3, level ?? 0));
  if (!n) return null;
  return (
    <span
      className="rounded-full bg-zinc-950/80 px-2 py-0.5 text-xs"
      role="img"
      aria-label={`Scare level ${n} of 3`}
      title={`Scare level ${n} of 3`}
    >
      {"👻".repeat(n)}
    </span>
  );
}

export default function SecretCard({
  secret,
  onStatusChange,
}: {
  secret: SecretListItem;
  onStatusChange: (slug: string, next: SecretStatus) => void;
}) {
  const map = secret.images?.find((i) => i.kind === "map") ?? secret.images?.[0];
  const chips = requirementChips(secret.requirements);
  const shown = chips.slice(0, 3);
  const v = VERIFICATION[secret.verification] ?? VERIFICATION.single_source;
  const href = `/secrets/${secret.slug}`;
  const found = secret.user_status === "found";
  const video = bestOf(secret.videos, secret.video_id);
  const located = locatedOf(secret.videos);
  const thumb = !map && video?.thumbnail_url ? video : null;

  return (
    <article
      className={`flex flex-col overflow-hidden rounded-xl border bg-zinc-900/50 transition-colors ${
        found ? "border-emerald-500/30" : "border-zinc-800 hover:border-zinc-700"
      }`}
    >
      <Link href={href} className="relative block aspect-video bg-zinc-800" tabIndex={-1} aria-hidden="true">
        {map ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={map.url}
            alt=""
            width={640}
            height={360}
            loading="lazy"
            decoding="async"
            className="h-full w-full object-cover"
          />
        ) : thumb ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={thumb.thumbnail_url!} alt="" loading="lazy" className="h-full w-full object-cover" />
            <span className="absolute inset-0 flex items-center justify-center">
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-black/70 text-lg text-white">▶</span>
            </span>
            <span className="absolute bottom-1.5 right-1.5 rounded bg-black/75 px-1.5 py-0.5 text-[11px] text-zinc-100">
              {compactViews(thumb.views)} views{thumb.start_s ? ` · at ${clock(thumb.start_s)}` : ""}
            </span>
          </>
        ) : (
          <span className="flex h-full items-center justify-center text-xs text-zinc-500">
            No location image yet
          </span>
        )}
        <span className="absolute left-2 top-2">
          <ScareMeter level={secret.is_paranormal ? secret.scare_level : 0} />
        </span>
        {found && (
          <span className="absolute right-2 top-2 rounded-full bg-emerald-600 px-2 py-0.5 text-xs font-medium text-white">
            Found
          </span>
        )}
      </Link>

      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="rounded-full border border-zinc-700 px-2 py-0.5 text-zinc-300">
            {secret.is_paranormal ? "👻 Paranormal" : CATEGORY_LABEL[secret.category] ?? "Easter egg"}
          </span>
          <span className={`rounded-full border px-2 py-0.5 ${v.style}`} title={v.help}>
            {v.label(secret.confirmed_count)}
          </span>
        </div>

        <h3 className="text-base font-semibold leading-snug">
          <Link href={href} className="text-zinc-100 hover:text-emerald-300 focus-visible:underline">
            {secret.title}
          </Link>
        </h3>

        <p className="text-xs text-zinc-400">
          <span aria-hidden="true">📍 </span>
          <span className="sr-only">Location: {locationText(secret).spoken}</span>
          <span aria-hidden="true">{locationText(secret).visible}</span>
        </p>

        {(secret.summary || secret.where_text) && (
          <p className="line-clamp-3 text-sm text-zinc-300">{secret.summary ?? secret.where_text}</p>
        )}

        {shown.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="What you need">
            {shown.map((c, i) => (
              <li
                key={i}
                title={c.label}
                className="max-w-full truncate rounded-md bg-zinc-800 px-2 py-1 text-xs text-zinc-200"
              >
                <span aria-hidden="true">{c.icon} </span>
                <span className="sr-only">{c.label}</span>
                <span aria-hidden="true">{c.text}</span>
              </li>
            ))}
            {chips.length > shown.length && (
              <li className="px-1 py-1 text-xs text-zinc-400">+{chips.length - shown.length} more</li>
            )}
          </ul>
        )}

        <div className="mt-auto flex items-center justify-between gap-2 pt-2">
          <FoundToggle
            slug={secret.slug}
            status={secret.user_status}
            onChange={(next) => onStatusChange(secret.slug, next)}
          />
          {video && (
            <a
              href={youtubeUrl(located ?? video)}
              target="_blank"
              rel="noopener noreferrer"
              className="ml-auto inline-flex min-h-11 items-center px-2 text-sm text-zinc-300 hover:text-white"
            >
              <span aria-hidden="true">▶ </span>YouTube<span className="sr-only"> video for {secret.title} (opens in a new tab)</span>
            </a>
          )}
          <Link
            href={href}
            className="inline-flex min-h-11 items-center px-2 text-sm text-emerald-400 hover:text-emerald-300"
          >
            Details<span aria-hidden="true"> →</span>
            <span className="sr-only"> about {secret.title}</span>
          </Link>
        </div>
      </div>
    </article>
  );
}
