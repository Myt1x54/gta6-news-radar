"use client";

import { useEffect, useMemo, useState } from "react";
import SecretCard from "./SecretCard";
import {
  DEFAULT_FILTERS,
  VIEWS,
  applyFilters,
  inView,
  regionLabel,
  type Filters,
  type SortKey,
  type StatusFilter,
  type ViewKey,
} from "@/lib/secrets";
import type { SecretListItem, SecretStatus } from "@/lib/types";

const PAGE = 30;

const field =
  "min-h-11 w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-100 outline-none focus-visible:border-emerald-400 focus-visible:ring-2 focus-visible:ring-emerald-400/40";

function toQuery(f: Filters): string {
  const p = new URLSearchParams();
  (Object.keys(f) as (keyof Filters)[]).forEach((k) => {
    const v = f[k];
    if (v !== DEFAULT_FILTERS[k]) p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

export default function SecretsBrowser({
  initialItems,
  initialFilters,
}: {
  initialItems: SecretListItem[];
  initialFilters: Filters;
}) {
  const [items, setItems] = useState(initialItems);
  const [f, setF] = useState<Filters>(initialFilters);
  const [limit, setLimit] = useState(PAGE);

  // Keep filters in the URL (Back works, views are shareable) without a reload.
  useEffect(() => {
    window.history.replaceState(null, "", `${window.location.pathname}${toQuery(f)}`);
  }, [f]);

  const set = <K extends keyof Filters>(k: K, v: Filters[K]) => {
    setF((prev) => ({ ...prev, [k]: v }));
    setLimit(PAGE);
  };

  const results = useMemo(() => applyFilters(items, f), [items, f]);
  const viewItems = useMemo(() => items.filter((s) => inView(s, f.view)), [items, f.view]);
  const foundInView = viewItems.filter((s) => s.user_status === "found").length;
  const counts = useMemo(
    () => Object.fromEntries(VIEWS.map((v) => [v.key, items.filter((s) => inView(s, v.key)).length])),
    [items],
  );
  const regions = useMemo(
    () => Array.from(new Set(items.map((s) => s.region ?? "unknown"))).sort((a, b) =>
      regionLabel(a).localeCompare(regionLabel(b)),
    ),
    [items],
  );
  const isFiltered =
    f.q !== "" || f.region !== "" || f.status !== "any" || f.night || f.sort !== DEFAULT_FILTERS.sort;

  function onStatusChange(slug: string, next: SecretStatus) {
    setItems((prev) => prev.map((s) => (s.slug === slug ? { ...s, user_status: next } : s)));
  }

  const viewLabel = VIEWS.find((v) => v.key === f.view)?.label ?? "All";

  return (
    <div>
      {/* View switcher: a few clear choices, each with its count */}
      <div role="group" aria-label="Choose what to browse" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            type="button"
            aria-pressed={f.view === v.key}
            onClick={() => set("view", v.key as ViewKey)}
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

      {/* Progress: visibility of status */}
      <div className="mt-4">
        <div className="flex items-baseline justify-between text-xs text-zinc-400">
          <label htmlFor="found-progress">Found in “{viewLabel}”</label>
          <span>
            {foundInView} of {viewItems.length}
          </span>
        </div>
        <progress
          id="found-progress"
          value={foundInView}
          max={Math.max(1, viewItems.length)}
          className="mt-1 h-2 w-full overflow-hidden rounded-full [&::-moz-progress-bar]:bg-emerald-500 [&::-webkit-progress-bar]:bg-zinc-800 [&::-webkit-progress-value]:bg-emerald-500"
        />
      </div>

      {/* Search + filters */}
      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label htmlFor="secret-search" className="mb-1 block text-xs font-medium text-zinc-400">
            Search by name or place
          </label>
          <input
            id="secret-search"
            type="search"
            value={f.q}
            onChange={(e) => set("q", e.target.value)}
            placeholder="e.g. lighthouse, UFO, Port Gellhorn"
            className={field}
            autoComplete="off"
          />
        </div>
        <div>
          <label htmlFor="secret-region" className="mb-1 block text-xs font-medium text-zinc-400">
            Area
          </label>
          <select id="secret-region" value={f.region} onChange={(e) => set("region", e.target.value)} className={field}>
            <option value="">All areas</option>
            {regions.map((r) => (
              <option key={r} value={r}>
                {regionLabel(r)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="secret-status" className="mb-1 block text-xs font-medium text-zinc-400">
            Your progress
          </label>
          <select
            id="secret-status"
            value={f.status}
            onChange={(e) => set("status", e.target.value as StatusFilter)}
            className={field}
          >
            <option value="any">Everything</option>
            <option value="todo">Not found yet</option>
            <option value="found">Found</option>
          </select>
        </div>
        <div>
          <label htmlFor="secret-sort" className="mb-1 block text-xs font-medium text-zinc-400">
            Sort by
          </label>
          <select id="secret-sort" value={f.sort} onChange={(e) => set("sort", e.target.value as SortKey)} className={field}>
            <option value="newest">Newest finds first</option>
            <option value="sources">Most confirmed</option>
            <option value="scariest">Scariest first</option>
            <option value="az">A–Z</option>
          </select>
        </div>
        <div className="flex items-end">
          <label className="flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-200">
            <input
              type="checkbox"
              checked={f.night}
              onChange={(e) => set("night", e.target.checked)}
              className="h-5 w-5 accent-emerald-500"
            />
            <span>🌙 Night-time events only</span>
          </label>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between gap-3">
        <p role="status" aria-live="polite" className="text-sm text-zinc-300">
          {results.length === 0
            ? "No matches"
            : `Showing ${Math.min(limit, results.length)} of ${results.length}`}
        </p>
        {isFiltered && (
          <button
            type="button"
            onClick={() => {
              setF({ ...DEFAULT_FILTERS, view: f.view });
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
          <p className="mt-1 text-xs text-zinc-400">Try another area, clear the search, or switch view.</p>
        </div>
      ) : (
        <>
          <ul className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            {results.slice(0, limit).map((s) => (
              <li key={s.slug} className="flex">
                <div className="w-full">
                  <SecretCard secret={s} onStatusChange={onStatusChange} />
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
