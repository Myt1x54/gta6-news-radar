"use client";

import { useState } from "react";
import { createClient } from "@/lib/supabase/client";
import type { ChannelIdea, IdeaStatus } from "@/lib/types";

const CATEGORY_LABEL: Record<string, string> = {
  challenge: "🏁 Challenge",
  side_activity: "🎯 Side activity",
  stunt: "💥 Stunt",
  experiment: "🧪 Experiment",
  comparison: "📊 Comparison",
  showcase: "🚗 Showcase",
  roleplay: "🎭 Roleplay",
  other: "🎮 Gameplay",
};

function potentialStyle(p: number): string {
  if (p >= 8) return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
  if (p >= 6) return "bg-amber-500/15 text-amber-300 border-amber-500/30";
  return "bg-zinc-500/15 text-zinc-300 border-zinc-500/30";
}

const ACTIONS: { status: IdeaStatus; label: string; on: string }[] = [
  { status: "saved", label: "★ Save", on: "bg-sky-500/15 text-sky-300 border-sky-500/30" },
  { status: "used", label: "✓ Used", on: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" },
  { status: "skipped", label: "✕ Skip", on: "bg-rose-500/15 text-rose-300 border-rose-500/30" },
];

export default function IdeaCard({
  idea,
  showKind = false,
}: {
  idea: ChannelIdea;
  showKind?: boolean;
}) {
  const [status, setStatus] = useState<IdeaStatus>(idea.status);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(false);

  const outline = idea.outline ?? [];
  const trends = idea.based_on?.trends ?? [];
  const category = CATEGORY_LABEL[idea.based_on?.category ?? "other"] ?? CATEGORY_LABEL.other;
  const potential = idea.potential ?? 0;

  async function setTo(next: IdeaStatus) {
    const target = next === status ? "new" : next; // click again to undo
    setSaving(true);
    const { error } = await createClient()
      .from("channel_ideas")
      .update({ status: target })
      .eq("id", idea.id);
    setSaving(false);
    if (!error) setStatus(target);
  }

  async function copy() {
    const text = [
      idea.title,
      idea.hook ? `Hook: ${idea.hook}` : "",
      idea.angle ? `Angle: ${idea.angle}` : "",
      ...outline.map((b, i) => `${i + 1}. ${b}`),
    ]
      .filter(Boolean)
      .join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard blocked (e.g. insecure context) — ignore
    }
  }

  return (
    <div
      className={`rounded-xl border bg-zinc-900/40 p-4 transition-colors ${
        status === "skipped" ? "border-zinc-800/60 opacity-50" : "border-zinc-800 hover:border-zinc-700"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap gap-1.5">
            <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-zinc-400">
              {category}
            </span>
            {showKind && (
              <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-zinc-400">
                {idea.kind === "long" ? "Long-form" : "Short"}
              </span>
            )}
          </div>
          <h3 className="text-base font-semibold leading-snug text-zinc-100">{idea.title}</h3>
        </div>
        <span
          className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-semibold ${potentialStyle(potential)}`}
          title="Estimated potential (0-10)"
        >
          {potential}/10
        </span>
      </div>

      {idea.hook && (
        <p className="mt-2 text-sm text-zinc-300">
          <span className="text-zinc-500">Hook: </span>“{idea.hook}”
        </p>
      )}
      {idea.why_now && (
        <p className="mt-1 text-xs text-zinc-500">⚡ {idea.why_now}</p>
      )}

      {open && (
        <div className="mt-3 space-y-2 border-t border-zinc-800 pt-3 text-sm">
          {idea.angle && (
            <p className="text-zinc-300">
              <span className="text-zinc-500">Angle: </span>
              {idea.angle}
            </p>
          )}
          {outline.length > 0 && (
            <ol className="list-decimal space-y-1 pl-5 text-zinc-300">
              {outline.map((beat, i) => (
                <li key={i}>{beat}</li>
              ))}
            </ol>
          )}
          {trends.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {trends.map((t, i) => (
                <span
                  key={i}
                  className="rounded-full border border-zinc-700 px-2 py-0.5 text-[11px] text-zinc-400"
                >
                  🔥 {t}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-zinc-800 pt-3">
        <button
          onClick={() => setOpen(!open)}
          className="mr-1 text-xs text-emerald-400 hover:text-emerald-300"
        >
          {open ? "Hide plan" : "Show plan"}
        </button>
        {ACTIONS.map((a) => (
          <button
            key={a.status}
            disabled={saving}
            onClick={() => setTo(a.status)}
            className={`rounded-full border px-2.5 py-1 text-xs transition disabled:opacity-50 ${
              status === a.status ? a.on : "border-zinc-700 text-zinc-500 hover:text-zinc-300"
            }`}
          >
            {a.label}
          </button>
        ))}
        <button
          onClick={copy}
          className="ml-auto rounded-full border border-zinc-700 px-2.5 py-1 text-xs text-zinc-500 hover:text-zinc-300"
        >
          {copied ? "Copied ✓" : "Copy"}
        </button>
      </div>
    </div>
  );
}
