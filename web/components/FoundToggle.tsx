"use client";

import { useState } from "react";
import { createClient } from "@/lib/supabase/client";
import type { SecretStatus } from "@/lib/types";

export default function FoundToggle({
  slug,
  status,
  onChange,
  size = "sm",
}: {
  slug: string;
  status: SecretStatus;
  onChange?: (next: SecretStatus) => void;
  size?: "sm" | "lg";
}) {
  const [current, setCurrent] = useState<SecretStatus>(status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const found = current === "found";

  async function toggle() {
    const next: SecretStatus = found ? "todo" : "found";
    setCurrent(next); // optimistic: instant feedback
    onChange?.(next);
    setBusy(true);
    setError(false);
    const { error: err } = await createClient()
      .from("secrets")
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
        aria-pressed={found}
        className={`min-h-11 rounded-full border font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 disabled:opacity-60 ${pad} ${
          found
            ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
            : "border-zinc-600 text-zinc-200 hover:border-zinc-400"
        }`}
      >
        {found ? "Found ✓" : "Mark found"}
      </button>
      <span role="status" className="text-xs text-rose-300">
        {error ? "Couldn't save — try again" : ""}
      </span>
    </span>
  );
}
