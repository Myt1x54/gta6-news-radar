"use client";

import { useEffect, useMemo, useState } from "react";
import GlitchCard from "./GlitchCard";
import {
  DEFAULT_GLITCH_FILTERS,
  GLITCH_VIEWS,
  applyGlitchFilters,
  categoryLabel,
  inGlitchView,
  type GlitchFilters,
  type GlitchSort,
  type GlitchView,
  type TriedFilter,
} from "@/lib/glitches";
import type { GlitchListItem, GlitchUserStatus } from "@/lib/types";

const PAGE = 30;

const field =
  "min-h-11 w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-100 outline-none focus-visible:border-emerald-400 focus-visible:ring-2 focus-visible:ring-emerald-400/40";

function toQuery(f: GlitchFilters): string {
  const p = new URLSearchParams();
  (Object.keys(f) as (keyof GlitchFilters)[]).forEach((k) => {
    if (f[k] !== DEFAULT_GLITCH_FILTERS[k]) p.set(k, String(f[k]));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

export default function GlitchesBrowser({
  initialItems,
  initialFilters,
}: {
  initialItems: GlitchListItem[];
  initialFilters: GlitchFilters;
}) {
  const [items, setItems] = useState(initialItems);
  const [f, setF] = useState<GlitchFilters>(initialFilters);
  const [limit, setLimit] = useState(PAGE);

  useEffect(() => {
    window.history.replaceState(null, "", `${window.location.pathname}${toQuery(f)}`);
  }, [f]);

  const set = <K extends keyof GlitchFilters>(k: K, v: GlitchFilters[K]) => {
    setF((prev) => ({ ...prev, [k]: v }));
    setLimit(PAGE);
  };

  const results = useMemo(() => applyGlitchFilters(items, f), [items, f]);
  const viewItems = useMemo(() => items.filter((g) => inGlitchView(g, f.view)), [items, f.view]);
  const triedInView = viewItems.filter((g) => g.user_status === "tried").length;
  const counts = useMemo(
    () => Object.fromEntries(GLITCH_VIEWS.map((v) => [v.key, items.filter((g) => inGlitchView(g, v.key)).length])),
    [items],
  );
  // Categories offered are only those present in the current view (no dead ends).
  const categories = useMemo(
    () => Array.from(new Set(viewItems.map((g) => g.category))).sort((a, b) => categoryLabel(a).localeCompare(categoryLabel(b))),
    [viewItems],
  );
  const isFiltered =
    f.q !== "" || f.category !== "" || f.tried !== "any" || f.video || f.sort !== DEFAULT_GLITCH_FILTERS.sort;
  const viewLabel = GLITCH_VIEWS.find((v) => v.key === f.view)?.label ?? "All";

  function onStatusChange(slug: string, next: GlitchUserStatus) {
    setItems((prev) => prev.map((g) => (g.slug === slug ? { ...g, user_status: next } : g)));
  }

  return (
    <div>
      <div role="group" aria-label="Choose what to browse" className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {GLITCH_VIEWS.map((v) => (
          <button
            key={v.key}
            type="button"
            aria-pressed={f.view === v.key}
            onClick={() => {
              setF((prev) => ({ ...prev, view: v.key as GlitchView, category: "" }));
              setLimit(PAGE);
            }}
            className={`min-h-12 rounded-xl border px-3 py-2 text-left text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 ${
              f.view === v.key
                ? "border-emerald-500/60 bg-emerald-500/10 text-zinc-50"
                : "border-zinc-800 bg-zinc-900/50 text-zinc-300 hover:border-zinc-600"
            }`}
          >
            <span aria-hidden="true" className="mr-1">{v.icon}</span>
            <span className="font-medium">{v.label}</span>
            <span className="block text-xs text-zinc-400">{counts[v.key] ?? 0} entries</span>
          </button>
        ))}
      </div>

      {f.view === "working" && (
        <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-200">
          <span aria-hidden="true">💾 </span>
          Make a manual save before trying any glitch: updates can close them, and a few can leave you stuck.
          Statuses are re-checked daily, and YouTube comments twice a day (“💬” shows what players report).
        </p>
      )}
      {f.view === "cheats" && (
        <p className="mt-3 rounded-lg border border-violet-500/30 bg-violet-500/10 px-3 py-2 text-xs leading-relaxed text-violet-200">
          <span aria-hidden="true">🎮 </span>
          Cheats unlock after the main story, each with its own goal. Enter them with the phone open: press
          Up, hold L1 / LB, press R1 / RB, then the code. Using one turns off saving and trophies.
        </p>
      )}

      <div className="mt-4">
        <div className="flex items-baseline justify-between text-xs text-zinc-400">
          <label htmlFor="tried-progress">Tried in “{viewLabel}”</label>
          <span>{triedInView} of {viewItems.length}</span>
        </div>
        <progress
          id="tried-progress"
          value={triedInView}
          max={Math.max(1, viewItems.length)}
          className="mt-1 h-2 w-full overflow-hidden rounded-full [&::-moz-progress-bar]:bg-emerald-500 [&::-webkit-progress-bar]:bg-zinc-800 [&::-webkit-progress-value]:bg-emerald-500"
        />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="sm:col-span-3">
          <label htmlFor="glitch-search" className="mb-1 block text-xs font-medium text-zinc-400">
            Search glitches, cheats and tricks
          </label>
          <input
            id="glitch-search"
            type="search"
            value={f.q}
            onChange={(e) => set("q", e.target.value)}
            placeholder="e.g. money, tank, god mode, police"
            className={field}
            autoComplete="off"
          />
        </div>
        <div>
          <label htmlFor="glitch-category" className="mb-1 block text-xs font-medium text-zinc-400">Type</label>
          <select id="glitch-category" value={f.category} onChange={(e) => set("category", e.target.value)} className={field}>
            <option value="">All types</option>
            {categories.map((c) => (
              <option key={c} value={c}>{categoryLabel(c)}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="glitch-tried" className="mb-1 block text-xs font-medium text-zinc-400">Your progress</label>
          <select id="glitch-tried" value={f.tried} onChange={(e) => set("tried", e.target.value as TriedFilter)} className={field}>
            <option value="any">Everything</option>
            <option value="todo">Not tried yet</option>
            <option value="tried">Tried</option>
          </select>
        </div>
        <div>
          <label htmlFor="glitch-sort" className="mb-1 block text-xs font-medium text-zinc-400">Sort by</label>
          <select id="glitch-sort" value={f.sort} onChange={(e) => set("sort", e.target.value as GlitchSort)} className={field}>
            <option value="tested">Working &amp; newest first</option>
            <option value="comments">Most “it works” comments this week</option>
            <option value="confidence">Most confirmed</option>
            <option value="az">A–Z</option>
          </select>
        </div>
      </div>

      <div className="mt-3">
        <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-sm text-zinc-200">
          <input
            type="checkbox"
            checked={f.video}
            onChange={(e) => set("video", e.target.checked)}
            className="h-5 w-5 accent-emerald-500"
          />
          Only show ones with a YouTube video
        </label>
      </div>

      <div className="mt-2 flex items-center justify-between gap-3">
        <p role="status" aria-live="polite" className="text-sm text-zinc-300">
          {results.length === 0 ? "No matches" : `Showing ${Math.min(limit, results.length)} of ${results.length}`}
        </p>
        {isFiltered && (
          <button
            type="button"
            onClick={() => {
              setF({ ...DEFAULT_GLITCH_FILTERS, view: f.view });
              setLimit(PAGE);
            }}
            className="min-h-11 rounded-lg px-3 text-sm text-emerald-400 hover:text-emerald-300"
          >
            Clear filters
          </button>
        )}
      </div>

      {results.length === 0 ? (
        <div className="mt-4 rounded-xl border border-zinc-800 bg-zinc-900/40 px-4 py-10 text-center">
          <p className="text-sm text-zinc-300">Nothing matches these filters.</p>
          <p className="mt-1 text-xs text-zinc-400">Clear the search, pick another type, or switch view.</p>
        </div>
      ) : (
        <>
          <ul className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            {results.slice(0, limit).map((g) => (
              <li key={g.slug} className="flex">
                <div className="w-full">
                  <GlitchCard glitch={g} onStatusChange={onStatusChange} />
                </div>
              </li>
            ))}
          </ul>
          {limit < results.length && (
            <div className="mt-6 text-center">
              <button
                type="button"
                onClick={() => setLimit((l) => l + PAGE)}
                className="min-h-11 rounded-lg border border-zinc-700 px-5 text-sm text-zinc-200 hover:border-zinc-500"
              >
                Show {Math.min(PAGE, results.length - limit)} more
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
