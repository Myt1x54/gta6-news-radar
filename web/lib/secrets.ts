import type { SecretListItem, SecretRequirements, Verification } from "./types";

/** Top-level views. Few, clear choices (Hick's law); nothing is hidden. */
export const VIEWS = [
  { key: "paranormal", label: "Paranormal & scary", icon: "👻" },
  { key: "eggs", label: "Easter eggs & secrets", icon: "🥚" },
  { key: "extras", label: "Collectibles & extras", icon: "🎒" },
  { key: "all", label: "All", icon: "🗂️" },
] as const;
export type ViewKey = (typeof VIEWS)[number]["key"];

const EXTRA_CATEGORIES = new Set(["collectible", "vehicle", "tip"]);

export function inView(s: SecretListItem, view: ViewKey): boolean {
  if (view === "all") return true;
  if (view === "paranormal") return s.is_paranormal;
  if (view === "extras") return !s.is_paranormal && EXTRA_CATEGORIES.has(s.category);
  return !s.is_paranormal && !EXTRA_CATEGORIES.has(s.category); // eggs
}

export const CATEGORY_LABEL: Record<string, string> = {
  secret: "Secret",
  reference: "Pop-culture reference",
  callback: "Callback to older GTA",
  cameo: "Cameo",
  collectible: "Collectible",
  vehicle: "Rare vehicle",
  music: "Music & radio",
  tip: "Gameplay tip",
  other: "Easter egg",
  paranormal: "Paranormal",
};

export const REGION_LABEL: Record<string, string> = {
  "vice-city": "Vice City",
  "leonida-keys": "Leonida Keys",
  grassrivers: "Grassrivers",
  "port-gellhorn": "Port Gellhorn",
  ambrosia: "Ambrosia",
  "mount-kalaga": "Mount Kalaga",
  unknown: "Unknown area",
};

export function regionLabel(r: string | null | undefined): string {
  if (!r) return "Unknown area";
  return REGION_LABEL[r] ?? r.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** "Place · Area", marking areas we inferred from map neighbours as approximate. */
export function locationText(s: { place: string | null; region: string | null; region_inferred?: boolean }): {
  visible: string;
  spoken: string;
} {
  const area = s.region ? `${s.region_inferred ? "≈ " : ""}${regionLabel(s.region)}` : "Unknown area";
  const spokenArea = s.region ? `${s.region_inferred ? "approximately " : ""}${regionLabel(s.region)}` : "unknown area";
  return {
    visible: [s.place, area].filter(Boolean).join(" · "),
    spoken: [s.place, spokenArea].filter(Boolean).join(", "),
  };
}

export const VERIFICATION: Record<
  Verification,
  { label: (n: number) => string; style: string; help: string }
> = {
  confirmed: {
    label: (n) => `✓ Confirmed · ${n} sources`,
    style: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
    help: "Reported by two or more independent outlets that agree.",
  },
  single_source: {
    label: () => "Single source",
    style: "border-amber-500/40 bg-amber-500/10 text-amber-300",
    help: "Only one outlet has reported this so far — may be incomplete.",
  },
  disputed: {
    label: () => "⚠ Disputed details",
    style: "border-rose-500/40 bg-rose-500/10 text-rose-300",
    help: "Sources disagree on some details. See the notes before you go.",
  },
  rumour: {
    label: () => "? Rumour",
    style: "border-zinc-500/40 bg-zinc-500/10 text-zinc-300",
    help: "Unverified: nobody has a repeatable way to trigger it yet.",
  },
};

export interface Chip {
  icon: string;
  text: string;
  label: string; // full text for screen readers / tooltips
}

/** Requirements as scannable labelled chips (recognition over recall). */
export function requirementChips(r: SecretRequirements | null | undefined): Chip[] {
  if (!r) return [];
  const chips: Chip[] = [];
  if (r.time) chips.push({ icon: "🌙", text: r.time, label: `Time: ${r.time}` });
  if (r.chapter) chips.push({ icon: "📖", text: r.chapter, label: `Story progress: ${r.chapter}` });
  if (r.character) chips.push({ icon: "👤", text: r.character, label: `Character: ${r.character}` });
  if (r.alone === true) chips.push({ icon: "🚶", text: "Go alone", label: "You must be alone" });
  if (r.alone === false) chips.push({ icon: "👥", text: "Partner OK", label: "Your partner can come" });
  if (r.vehicle) chips.push({ icon: "🚤", text: r.vehicle, label: `Getting there: ${r.vehicle}` });
  if (r.weather) chips.push({ icon: "🌧️", text: r.weather, label: `Weather: ${r.weather}` });
  for (const item of r.items ?? []) chips.push({ icon: "🎒", text: item, label: `Bring or know: ${item}` });
  for (const o of r.other ?? []) chips.push({ icon: "ℹ️", text: o, label: o });
  return chips;
}

const NIGHT = /night|midnight|\b(1[0-2]|[1-9])\s?(am|a\.m\.)|dark|after dark|10 ?pm|11 ?pm/i;
export function isNightOnly(r: SecretRequirements | null | undefined): boolean {
  return !!r?.time && NIGHT.test(r.time);
}

export type SortKey = "newest" | "az" | "sources" | "scariest";
export type StatusFilter = "any" | "todo" | "found" | "skipped";

export interface Filters {
  view: ViewKey;
  q: string;
  region: string;
  status: StatusFilter;
  night: boolean;
  sort: SortKey;
}

export const DEFAULT_FILTERS: Filters = {
  view: "paranormal",
  q: "",
  region: "",
  status: "any",
  night: false,
  sort: "newest",
};

export function applyFilters(items: SecretListItem[], f: Filters): SecretListItem[] {
  const q = f.q.trim().toLowerCase();
  const out = items.filter((s) => {
    if (!inView(s, f.view)) return false;
    if (f.region && (s.region ?? "unknown") !== f.region) return false;
    if (f.status !== "any" && s.user_status !== f.status) return false;
    if (f.night && !isNightOnly(s.requirements)) return false;
    if (q) {
      const hay = [s.title, s.summary, s.place, s.where_text, regionLabel(s.region)]
        .join(" ")
        .toLowerCase();
      if (!q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  });
  const by: Record<SortKey, (a: SecretListItem, b: SecretListItem) => number> = {
    newest: (a, b) => (b.first_listed ?? "").localeCompare(a.first_listed ?? ""),
    az: (a, b) => a.title.localeCompare(b.title),
    sources: (a, b) => b.confirmed_count - a.confirmed_count,
    scariest: (a, b) => (b.scare_level ?? 0) - (a.scare_level ?? 0),
  };
  return out.sort(by[f.sort]);
}
