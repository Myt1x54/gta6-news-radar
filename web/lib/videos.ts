import type { CommentVerdict, VideoDetail, VideoEntry } from "./types";

/** Embedded select for list pages: entry -> its video links -> the video. */
export const VIDEO_LINKS_SELECT =
  "video_links(start_s,place,location_at_s,location_confidence," +
  "yt_videos(video_id,title,channel,thumbnail_url,duration_s,views,topic,verdict,works_7d,fails_7d,patched_7d," +
  "works_total,fails_total,patched_total,scam_risk,status))";

/** Select on video_links for detail pages. */
export const VIDEO_DETAIL_SELECT =
  "start_s,name,summary,place,region,location_how,location_at_s,location_confidence,steps," +
  "yt_videos(video_id,title,channel,thumbnail_url,duration_s,views,likes,published_at,topic,is_compilation,verdict," +
  "works_7d,fails_7d,patched_7d,works_total,fails_total,patched_total,comments_read,last_works_at,platform_notes," +
  "comments_summary,comments_checked_at,scam_risk,scam_note,analysis,status)";

type Raw = Record<string, unknown> & { yt_videos?: Record<string, unknown> | null };

/** video_links rows (with their embedded video) -> flat entries, live videos only. */
export function flattenLinks<T extends VideoEntry = VideoEntry>(links: unknown): T[] {
  const out: T[] = [];
  for (const l of (links as Raw[] | null) ?? []) {
    const v = l.yt_videos;
    if (!v || v.status !== "active") continue;
    const { yt_videos: _v, ...link } = l;
    void _v;
    const analysis = (v.analysis ?? null) as { platforms?: string | null } | null;
    out.push({ ...v, ...link, platforms: analysis?.platforms ?? null, analysis: undefined } as unknown as T);
  }
  return out;
}

/** Strip the embed from list rows: row.video_links -> row.videos. */
export function withVideos<T extends { videos?: VideoEntry[] }>(rows: unknown): T[] {
  return ((rows as (Record<string, unknown>)[] | null) ?? []).map((r) => {
    const { video_links, ...rest } = r;
    return { ...rest, videos: flattenLinks(video_links) } as unknown as T;
  });
}

/** What YouTube commenters say. Always icon + words, never colour alone. */
export const VERDICT: Record<CommentVerdict, { label: string; short: string; icon: string; style: string }> = {
  works: { label: "Commenters say it works", short: "Works (comments)", icon: "✓", style: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300" },
  mixed: { label: "Comments are mixed", short: "Mixed (comments)", icon: "±", style: "border-amber-500/40 bg-amber-500/10 text-amber-300" },
  fails: { label: "Commenters say it doesn't work", short: "Not working (comments)", icon: "✕", style: "border-rose-500/40 bg-rose-500/10 text-rose-300" },
  patched: { label: "Commenters say it's patched", short: "Patched (comments)", icon: "✕", style: "border-zinc-500/40 bg-zinc-500/10 text-zinc-300" },
  fake: { label: "Commenters call it fake", short: "Fake (comments)", icon: "⚠", style: "border-rose-500/40 bg-rose-500/10 text-rose-300" },
  unknown: { label: "Not enough comments yet", short: "Few comments", icon: "…", style: "border-zinc-600 bg-zinc-800/60 text-zinc-300" },
};

export const VERDICT_RANK: Record<CommentVerdict, number> = { works: 5, mixed: 3, unknown: 2, fails: 1, patched: 0, fake: 0 };

function score(v: VideoEntry): number {
  return (
    VERDICT_RANK[v.verdict] * 10 +
    Math.log10((v.views ?? 0) + 10) +
    (v.place ? 4 + (v.location_confidence === "high" ? 2 : 0) : 0) -
    (v.scam_risk ? 3 : 0)
  );
}

/** Best video first: the one the job picked (video_id), then by score. */
export function sortVideos<T extends VideoEntry>(videos: T[], chosen?: string | null): T[] {
  return [...videos].sort(
    (a, b) => Number(b.video_id === chosen) - Number(a.video_id === chosen) || score(b) - score(a),
  );
}

export function bestOf<T extends VideoEntry>(videos: T[] | undefined, chosen?: string | null): T | null {
  return videos?.length ? sortVideos(videos, chosen)[0] : null;
}

/** The first video that names the spot (prefer "named on screen/said"). */
export function locatedOf<T extends VideoEntry>(videos: T[] | undefined): T | null {
  const loc = (videos ?? []).filter((v) => v.place);
  return loc.find((v) => v.location_confidence === "high") ?? loc[0] ?? null;
}

/** Link to the video at the moment this entry starts (or the spot is shown). */
export function youtubeUrl(v: Pick<VideoEntry, "video_id" | "start_s" | "location_at_s">, at?: number | null): string {
  const t = Math.floor(at ?? v.location_at_s ?? v.start_s ?? 0);
  return `https://www.youtube.com/watch?v=${v.video_id}${t > 0 ? `&t=${t}s` : ""}`;
}

/** 74 -> "1:14" */
export function clock(seconds: number | null | undefined): string | null {
  if (seconds == null || Number.isNaN(seconds)) return null;
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

export function compactViews(n: number | null | undefined): string {
  if (!n) return "0";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}K`;
  return String(n);
}

export type { VideoDetail, VideoEntry };
