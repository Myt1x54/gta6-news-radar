"use client";

import { useState } from "react";
import { VerdictBadge } from "./GlitchCard";
import TimeAgo from "./TimeAgo";
import { VERDICT, clock, compactViews, youtubeUrl } from "@/lib/videos";
import type { VideoDetail } from "@/lib/types";

/** Embedded player + link to YouTube + "jump to the spot" + steps with
 *  timestamps (+ the comment check for glitch videos). Other videos of the
 *  same entry can be switched in. */
export default function VideoPanel({
  videos,
  kind,
}: {
  videos: VideoDetail[];
  kind: "glitch" | "trick" | "secret";
}) {
  const [currentId, setCurrentId] = useState(videos[0]?.video_id);
  const v = videos.find((x) => x.video_id === currentId) ?? videos[0];
  const [start, setStart] = useState<{ t: number; autoplay: boolean }>({
    t: v?.start_s ?? v?.location_at_s ?? 0,
    autoplay: false,
  });
  if (!v) return null;

  const locAt = v.location_at_s;
  const src = `https://www.youtube-nocookie.com/embed/${v.video_id}?start=${Math.floor(start.t)}&rel=0${start.autoplay ? "&autoplay=1" : ""}`;
  const jump = (t: number) => setStart({ t, autoplay: true });
  const steps = v.steps ?? [];
  const showComments = kind === "glitch" && v.topic === "glitch";
  const recent = v.works_7d + v.fails_7d + v.patched_7d;
  const total = v.works_total + v.fails_total + v.patched_total;
  const counts =
    recent >= 3
      ? { w: v.works_7d, f: v.fails_7d, p: v.patched_7d, label: "in the last 7 days" }
      : { w: v.works_total, f: v.fails_total, p: v.patched_total, label: `in the ${v.comments_read} comments read` };
  const sum = Math.max(1, counts.w + counts.f + counts.p);

  return (
    <div className="space-y-6">
      <section aria-labelledby="watch" className="mt-7">
        <h2 id="watch" className="mb-2 text-base font-semibold text-zinc-100">
          {kind === "secret" ? "Watch it on YouTube" : "Watch how it’s done"}
        </h2>
        <div className="aspect-video overflow-hidden rounded-xl border border-zinc-800 bg-black">
          <iframe
            key={src}
            src={src}
            title={`YouTube video: ${v.title}`}
            className="h-full w-full"
            allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; autoplay"
            allowFullScreen
            loading="lazy"
            referrerPolicy="strict-origin-when-cross-origin"
          />
        </div>
        <p className="mt-2 text-xs text-zinc-400">
          {v.title} · {v.channel} · {compactViews(v.views)} views
          {v.is_compilation && v.start_s ? ` · this one starts at ${clock(v.start_s)}` : ""}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {locAt != null && (
            <button
              type="button"
              onClick={() => jump(locAt)}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-emerald-500/50 bg-emerald-500/10 px-4 text-sm font-medium text-emerald-200 hover:bg-emerald-500/20"
            >
              <span aria-hidden="true">📍</span> Jump to where the spot is shown ({clock(locAt)})
            </button>
          )}
          <a
            href={youtubeUrl(v, start.t || null)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-800 px-4 text-sm font-medium text-zinc-100 hover:border-zinc-500"
          >
            <span aria-hidden="true">▶</span> Open on YouTube
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </div>
        {v.scam_risk && v.scam_note && (
          <p className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">
            <span aria-hidden="true">⚠ </span>
            {v.scam_note}
          </p>
        )}
      </section>

      {steps.length > 0 && (
        <section aria-labelledby="video-steps">
          <h2 id="video-steps" className="mb-2 text-base font-semibold text-zinc-100">
            Step by step in this video
          </h2>
          <ol className="space-y-2">
            {steps.map((st, i) => (
              <li key={i} className="flex gap-3 text-sm leading-relaxed text-zinc-300">
                {st.at_s != null ? (
                  <button
                    type="button"
                    onClick={() => jump(st.at_s as number)}
                    className="h-8 min-w-14 shrink-0 rounded-md border border-zinc-700 bg-zinc-800 px-2 font-mono text-xs text-emerald-300 hover:border-emerald-500"
                    aria-label={`Play from ${clock(st.at_s)}`}
                  >
                    {clock(st.at_s)}
                  </button>
                ) : (
                  <span aria-hidden="true" className="flex h-8 min-w-14 shrink-0 items-center justify-center text-xs text-zinc-500">
                    {i + 1}
                  </span>
                )}
                <span className="pt-1">
                  <span className="sr-only">Step {i + 1}: </span>
                  {st.text}
                </span>
              </li>
            ))}
          </ol>
          <p className="mt-2 text-[11px] text-zinc-500">
            Written by AI from watching the video{v.platforms ? ` · shown on ${v.platforms}` : ""}. Check it against
            the footage.
          </p>
        </section>
      )}

      {showComments && (
        <section aria-labelledby="comments" className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 id="comments" className="text-base font-semibold text-zinc-100">
            Does it still work? What commenters say
          </h2>
          {v.comments_checked_at ? (
            <>
              <div className="mt-2">
                <VerdictBadge verdict={v.verdict} className="text-xs" />
              </div>
              <p className="mt-2 text-sm text-zinc-300">{v.comments_summary ?? VERDICT[v.verdict].label}</p>
              {total > 0 && (
                <div className="mt-3">
                  <div className="flex h-2.5 overflow-hidden rounded-full bg-zinc-800" aria-hidden="true">
                    <div className="bg-emerald-500" style={{ width: `${(counts.w / sum) * 100}%` }} />
                    <div className="bg-rose-500" style={{ width: `${(counts.f / sum) * 100}%` }} />
                    <div className="bg-zinc-400" style={{ width: `${(counts.p / sum) * 100}%` }} />
                  </div>
                  <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-300">
                    <li>
                      <span className="text-emerald-400" aria-hidden="true">■ </span>
                      {counts.w} say it worked
                    </li>
                    <li>
                      <span className="text-rose-400" aria-hidden="true">■ </span>
                      {counts.f} say it didn&apos;t
                    </li>
                    <li>
                      <span className="text-zinc-400" aria-hidden="true">■ </span>
                      {counts.p} say patched
                    </li>
                    <li className="text-zinc-500">{counts.label}</li>
                  </ul>
                </div>
              )}
              {v.platform_notes && <p className="mt-2 text-xs text-amber-200">🎮 {v.platform_notes}</p>}
              <p className="mt-2 text-[11px] text-zinc-500">
                {v.last_works_at && (
                  <>
                    Last “it works” comment <TimeAgo iso={v.last_works_at} /> ·{" "}
                  </>
                )}
                Checked <TimeAgo iso={v.comments_checked_at} />. Bot-like praise and the creator&apos;s own comments
                don&apos;t count.
              </p>
            </>
          ) : (
            <p className="mt-2 text-sm text-zinc-400">Comments haven&apos;t been checked yet: this happens twice a day.</p>
          )}
        </section>
      )}

      {videos.length > 1 && (
        <section aria-labelledby="more-videos">
          <h2 id="more-videos" className="mb-2 text-base font-semibold text-zinc-100">
            Other videos ({videos.length - 1})
          </h2>
          <ul className="space-y-2">
            {videos
              .filter((x) => x.video_id !== v.video_id)
              .map((x) => (
                <li key={x.video_id} className="flex items-stretch gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setCurrentId(x.video_id);
                      setStart({ t: x.start_s ?? x.location_at_s ?? 0, autoplay: false });
                    }}
                    className="flex min-w-0 flex-1 items-center gap-3 rounded-lg border border-zinc-800 bg-zinc-900/40 p-2 text-left hover:border-zinc-600"
                  >
                    {x.thumbnail_url && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={x.thumbnail_url} alt="" loading="lazy" className="h-14 w-24 shrink-0 rounded object-cover" />
                    )}
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 text-sm text-zinc-200">{x.title}</span>
                      <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-400">
                        {kind === "glitch" && x.topic === "glitch" && <VerdictBadge verdict={x.verdict} />}
                        {x.channel} · {compactViews(x.views)} views
                      </span>
                    </span>
                  </button>
                  <a
                    href={youtubeUrl(x)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex w-12 shrink-0 items-center justify-center rounded-lg border border-zinc-800 text-zinc-300 hover:border-zinc-600 hover:text-white"
                    aria-label={`Open ${x.title} on YouTube (new tab)`}
                  >
                    <span aria-hidden="true">↗</span>
                  </a>
                </li>
              ))}
          </ul>
        </section>
      )}
    </div>
  );
}
