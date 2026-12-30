import type { GlitchListItem, GlitchStatus, VideoEntry } from "./types";
import { VERDICT_RANK, bestOf } from "./videos";

/** Top-level views: a handful of clear choices (Hick's law), each with a count. */
export const GLITCH_VIEWS = [
  { key: "working", label: "Working glitches", icon: "⚡" },
  { key: "cheats", label: "Cheat codes", icon: "🎮" },
  { key: "tricks", label: "Tricks & tips", icon: "💡" },
  { key: "dead", label: "Patched, fake & bugs", icon: "🚫" },
  { key: "all", label: "All", icon: "🗂️" },
] as const;
export type GlitchView = (typeof GLITCH_VIEWS)[number]["key"];

export function inGlitchView(g: GlitchListItem, view: GlitchView): boolean {
  switch (view) {
    case "all":
      return true;
    case "working":
      return g.kind === "glitch" && (g.status === "works" || g.status === "reported");
    case "cheats":
      return g.kind === "cheat";
    case "tricks":
      return g.kind === "trick";
    case "dead":
      return g.kind === "bug" || g.kind === "fake" || (g.kind === "glitch" && g.status === "patched");
  }
}

/** Status = the one thing users must read first: colour + icon + words (never colour alone). */
export const STATUS: Record<GlitchStatus, { label: string; icon: string; style: string; bar: string; help: string }> = {
  works: {
    label: "Works now",
    icon: "✓",
    style: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
    bar: "bg-emerald-500",
    help: "Confirmed working on the latest game update.",
  },
  reported: {
    label: "Reported, unverified",
    icon: "?",
    style: "border-amber-500/40 bg-amber-500/10 text-amber-300",
    bar: "bg-amber-500",
    help: "Reported by a player or outlet but not independently re-tested yet. Save first.",
  },
  patched: {
    label: "Patched",
    icon: "✕",
    style: "border-zinc-500/40 bg-zinc-500/10 text-zinc-300",
    bar: "bg-zinc-500",
    help: "Rockstar fixed this in an update — it no longer works.",
  },
  fake: {
    label: "Fake / scam",
    icon: "⚠",
    style: "border-rose-500/40 bg-rose-500/10 text-rose-300",
    bar: "bg-rose-500",
    help: "Debunked. Don't waste time on it — and never download anything for it.",
  },
  bug_fixed: {
    label: "Bug fixed",
    icon: "✓",
    style: "border-sky-500/40 bg-sky-500/10 text-sky-300",
    bar: "bg-sky-500",
    help: "A game bug that Rockstar has fixed.",
  },
  bug_open: {
    label: "Bug, not fixed",
    icon: "!",
    style: "border-orange-500/40 bg-orange-500/10 text-orange-300",
    bar: "bg-orange-500",
    help: "A known game bug that is still there. See the workaround.",
  },
  official: {
    label: "Official cheat",
    icon: "★",
    style: "border-violet-500/40 bg-violet-500/10 text-violet-300",
    bar: "bg-violet-500",
    help: "Built into the game by Rockstar.",
  },
};

export const CONFIDENCE: Record<string, string> = {
  several: "Several sources",
  single: "One source",
  official: "Rockstar notes",
  disputed: "Sources disagree",
  contradicted: "Contradicted",
};

export const GLITCH_CATEGORY: Record<string, string> = {
  money: "Money",
  outfit: "Outfits & clothing",
  vehicles: "Vehicles",
  weapons: "Weapons",
  combat: "Combat",
  invincibility: "Invincibility",
  relationship: "Relationship",
  access: "Locked places",
  camera: "Camera",
  performance: "Performance",
  progression: "Story & progress",
  stealth: "Stealth",
  police: "Police & wanted",
  map: "Map",
  time: "Time of day",
  other: "Other",
  player: "Player cheats",
  vehicle_spawn: "Vehicle spawns",
  environment: "World cheats",
  screen_filter: "Screen filters",
};

export function categoryLabel(c: string): string {
  return GLITCH_CATEGORY[c] ?? c.replace(/_/g, " ");
}

const ARROW: Record<string, string> = { up: "↑", down: "↓", left: "←", right: "→" };

/** "Up, Down, Left" -> ["↑","↓","←"]; non-direction tokens are kept as text. */
export function codeArrows(code: string): string[] {
  return code.split(/,\s*/).map((t) => ARROW[t.trim().toLowerCase()] ?? t.trim());
}

/** The glitch's chosen video (the job stores it in video_id), else the best-rated one. */
export function bestVideo(g: GlitchListItem): VideoEntry | null {
  return bestOf(g.videos, g.video_id);
}

export type GlitchSort = "tested" | "comments" | "az" | "confidence";
export type TriedFilter = "any" | "todo" | "tried";

export interface GlitchFilters {
  view: GlitchView;
  q: string;
  category: string;
  tried: TriedFilter;
  sort: GlitchSort;
  video: boolean;
}

export const DEFAULT_GLITCH_FILTERS: GlitchFilters = {
  view: "working",
  q: "",
  category: "",
  tried: "any",
  sort: "tested",
  video: false,
};

const CONF_RANK: Record<string, number> = { official: 4, several: 3, single: 2, disputed: 1, contradicted: 0 };
const STATUS_RANK: Record<GlitchStatus, number> = {
  works: 6, official: 5, reported: 4, bug_open: 3, bug_fixed: 2, patched: 1, fake: 0,
};

function vrank(g: GlitchListItem): number {
  const v = bestVideo(g);
  return v ? VERDICT_RANK[v.verdict] : -1;
}

export function applyGlitchFilters(items: GlitchListItem[], f: GlitchFilters): GlitchListItem[] {
  const q = f.q.trim().toLowerCase();
  const out = items.filter((g) => {
    if (!inGlitchView(g, f.view)) return false;
    if (f.category && g.category !== f.category) return false;
    if (f.tried !== "any" && (g.user_status === "tried" ? "tried" : "todo") !== f.tried) return false;
    if (f.video && !g.videos?.length) return false;
    if (q) {
      const hay = [g.title, g.summary, g.effect, g.place, categoryLabel(g.category), g.code]
        .join(" ")
        .toLowerCase();
      if (!q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  });
  const by: Record<GlitchSort, (a: GlitchListItem, b: GlitchListItem) => number> = {
    // Working first, then most recently tested/listed.
    tested: (a, b) =>
      STATUS_RANK[b.status] - STATUS_RANK[a.status] ||
      vrank(b) - vrank(a) ||
      (b.last_tested ?? b.first_listed ?? "").localeCompare(a.last_tested ?? a.first_listed ?? ""),
    // Most "it works for me" comments this week first.
    comments: (a, b) =>
      (bestVideo(b)?.works_7d ?? -1) - (bestVideo(a)?.works_7d ?? -1) || vrank(b) - vrank(a),
    az: (a, b) => a.title.localeCompare(b.title),
    confidence: (a, b) => (CONF_RANK[b.confidence] ?? 0) - (CONF_RANK[a.confidence] ?? 0),
  };
  return out.sort(by[f.sort]);
}

/** "21 Dec 2026" from an ISO date, without timezone drift. */
export function shortDate(iso: string | null): string | null {
  if (!iso) return null;
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return null;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${d} ${months[m - 1]} ${y}`;
}
