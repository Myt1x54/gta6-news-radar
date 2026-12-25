"use client";

import { useState } from "react";
import { createClient } from "@/lib/supabase/client";

/** Optimistic on/off progress toggle for a row's `user_status`.
 *  Defaults fit the Secrets tab ("found"); the Glitches tab passes "tried". */
export default function FoundToggle<S extends string>({
  slug,
  status,
  onChange,
  size = "sm",
  table = "secrets",
  onValue = "found" as S,
  offValue = "todo" as S,
  onLabel = "Found ✓",
  offLabel = "Mark found",
}: {
  slug: string;
  status: S;
  onChange?: (next: S) => void;
  size?: "sm" | "lg";
  table?: string;
  onValue?: S;
  offValue?: S;
  onLabel?: string;
  offLabel?: string;
}) {
  const [current, setCurrent] = useState<S>(status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const on = current === onValue;

  async function toggle() {
    const next = on ? offValue : onValue;
    setCurrent(next); // optimistic: instant feedback
    onChange?.(next);
    setBusy(true);
    setError(false);
    const { error: err } = await createClient()
      .from(table)
      .update({ user_status: next })
      .eq("slug", slug);
    setBusy(false);
    if (err) {
      setCurrent(current); // roll back and say so
      onChange?.(current);
      setError(true);
    }
  }

  const pad = size === "lg" ? "px-4 py-2.5 text-sm" : "px-3 py-2 text-xs";
  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        onClick={toggle}
        disabled={busy}
        aria-pressed={on}
        className={`min-h-11 rounded-full border font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 disabled:opacity-60 ${pad} ${
          on
            ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
            : "border-zinc-600 text-zinc-200 hover:border-zinc-400"
        }`}
      >
        {on ? onLabel : offLabel}
      </button>
      <span role="status" className="text-xs text-rose-300">
        {error ? "Couldn't save — try again" : ""}
      </span>
    </span>
  );
}
