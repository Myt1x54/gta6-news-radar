import Link from "next/link";
import { notFound } from "next/navigation";
import Header from "@/components/Header";
import FoundToggle from "@/components/FoundToggle";
import { CheatCode, StatusBadge } from "@/components/GlitchCard";
import { createClient } from "@/lib/supabase/server";
import { CONFIDENCE, STATUS, categoryLabel, shortDate } from "@/lib/glitches";
import { requirementChips } from "@/lib/secrets";
import type { Glitch, GlitchUserStatus } from "@/lib/types";

export const dynamic = "force-dynamic";

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-7">
      <h2 id={id} className="mb-2 text-base font-semibold text-zinc-100">
        {title}
      </h2>
      {children}
    </section>
  );
}

export default async function GlitchPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const supabase = await createClient();
  const { data } = await supabase.from("glitches").select("*").eq("slug", slug).maybeSingle();
  if (!data) notFound();
  const g = data as Glitch;

  const st = STATUS[g.status] ?? STATUS.reported;
  const chips = requirementChips(g.requirements);
  const steps = g.steps ?? [];
  const sources = g.sources ?? [];
  const pending = g.origin === "tracker" && !g.enriched_at;
  const tested = shortDate(g.last_tested);
  const changed = shortDate(g.status_changed_at);
  const dead = g.status === "patched" || g.status === "fake";

  return (
    <>
      <Header />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-5">
        <Link href="/glitches" className="inline-flex min-h-11 items-center text-sm text-zinc-400 hover:text-zinc-200">
          <span aria-hidden="true">←&nbsp;</span>All glitches &amp; tricks
        </Link>

        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
          <StatusBadge status={g.status} />
          <span className="rounded-full border border-zinc-700 px-2 py-0.5 text-zinc-300">{categoryLabel(g.category)}</span>
        </div>

        <h1 className="mt-2 text-2xl font-semibold leading-tight text-zinc-50">{g.title.replace(/^Cheat: /, "")}</h1>
        {g.place && (
          <p className="mt-1 text-sm text-zinc-400">
            <span aria-hidden="true">📍 </span>
            <span className="sr-only">Where: </span>
            {g.place}
          </p>
        )}

        {/* Status panel: visibility of system status */}
        <div className={`mt-4 rounded-xl border px-4 py-3 ${st.style}`}>
          <p className="text-sm font-semibold">
            <span aria-hidden="true">{st.icon} </span>
            {st.label}
          </p>
          <p className="mt-0.5 text-xs opacity-90">{g.status_note ?? st.help}</p>
          <p className="mt-1 text-[11px] opacity-75">
            {[
              CONFIDENCE[g.confidence],
              tested ? `last tested ${tested}` : null,
              changed ? `status changed ${changed}` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>

        {!dead && (
          <div className="mt-4">
            <FoundToggle<GlitchUserStatus>
              slug={g.slug}
              status={g.user_status}
              size="lg"
              table="glitches"
              onValue="tried"
              offValue="todo"
              onLabel="Tried ✓"
              offLabel="Mark as tried"
            />
          </div>
        )}

        {g.code && (
          <Section id="code" title="Code">
            <CheatCode code={g.code} size="lg" />
            <p className="mt-2 text-xs text-zinc-400">{g.code}</p>
          </Section>
        )}

        {pending ? (
          <p className="mt-6 rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-3 text-sm text-zinc-300">
            This one was just added to the tracker; the step-by-step write-up appears within a few hours.
            Until then, use the sources below.
          </p>
        ) : (
          <>
            {(g.summary || g.effect) && (
              <Section id="what" title="What it does">
                {g.summary && <p className="text-sm leading-relaxed text-zinc-300">{g.summary}</p>}
                {g.effect && (
                  <p className="mt-2 rounded-lg bg-zinc-900/60 px-3 py-2 text-sm text-zinc-200">
                    <span aria-hidden="true">🎯 </span>
                    <span className="font-medium">You get:</span> {g.effect}
                  </p>
                )}
              </Section>
            )}

            {g.unlock && (
              <Section id="unlock" title="How to unlock it">
                <p className="text-sm text-zinc-300">🔓 {g.unlock} (after finishing the main story)</p>
              </Section>
            )}

            {chips.length > 0 && (
              <Section id="need" title="What you need">
                <ul className="space-y-2">
                  {chips.map((c, i) => (
                    <li key={i} className="flex gap-3 rounded-lg bg-zinc-900/60 px-3 py-2 text-sm text-zinc-200">
                      <span aria-hidden="true">{c.icon}</span>
                      <span>{c.label}</span>
                    </li>
                  ))}
                </ul>
              </Section>
            )}

            {steps.length > 0 && (
              <Section id="how" title={dead ? "How it used to work" : "How to do it"}>
                <ol className="space-y-2">
                  {steps.map((step, i) => (
                    <li key={i} className="flex gap-3 text-sm leading-relaxed text-zinc-300">
                      <span
                        aria-hidden="true"
                        className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-xs font-semibold text-emerald-300"
                      >
                        {i + 1}
                      </span>
                      <span>
                        <span className="sr-only">Step {i + 1}: </span>
                        {step}
                      </span>
                    </li>
                  ))}
                </ol>
              </Section>
            )}

            {g.warning && (
              <Section id="warning" title="⚠ Before you try it">
                <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm leading-relaxed text-amber-200">
                  {g.warning}
                </p>
              </Section>
            )}
          </>
        )}

        {g.notes && (
          <Section id="disputes" title="What sources disagree on">
            <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm leading-relaxed text-rose-200">
              {g.notes}
            </p>
          </Section>
        )}

        {sources.length > 0 && (
          <Section id="sources" title={`Sources (${sources.length})`}>
            <ul className="space-y-2">
              {sources.map((src) => (
                <li key={src.url} className="text-sm">
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-zinc-200 underline decoration-zinc-600 underline-offset-2 hover:text-emerald-300"
                  >
                    {src.title || src.site || src.url}
                    <span className="sr-only"> (opens in a new tab)</span>
                  </a>
                  {src.site && <span className="ml-2 text-xs text-zinc-500">{src.site}</span>}
                </li>
              ))}
            </ul>
          </Section>
        )}
      </main>
    </>
  );
}
