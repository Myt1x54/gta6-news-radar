import Header from "@/components/Header";
import IdeaCard from "@/components/IdeaCard";
import TimeAgo from "@/components/TimeAgo";
import { createClient } from "@/lib/supabase/server";
import type { ChannelIdea } from "@/lib/types";

export const dynamic = "force-dynamic";

const REFRESH_HOURS = 11; // keep in sync with collector config IDEAS_REFRESH_HOURS

function Section({
  id,
  title,
  subtitle,
  ideas,
  storyTitles,
  showKind = false,
}: {
  id: string;
  title: string;
  subtitle: string;
  ideas: ChannelIdea[];
  storyTitles: Record<string, string>;
  showKind?: boolean;
}) {
  return (
    <section id={id} className="mt-6 scroll-mt-20">
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="text-sm font-semibold text-zinc-200">{title}</h2>
        <span className="text-xs text-zinc-500">{subtitle}</span>
      </div>
      {ideas.length === 0 ? (
        <p className="rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-6 text-center text-sm text-zinc-500">
          Nothing here yet.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {ideas.map((idea) => (
            <IdeaCard key={idea.id} idea={idea} storyTitles={storyTitles} showKind={showKind} />
          ))}
        </div>
      )}
    </section>
  );
}

export default async function IdeasPage() {
  const supabase = await createClient();

  const { data: latestRow, error: tableError } = await supabase
    .from("channel_ideas")
    .select("batch_at")
    .order("batch_at", { ascending: false })
    .limit(1);

  const latest = latestRow?.[0]?.batch_at as string | undefined;

  let batch: ChannelIdea[] = [];
  let saved: ChannelIdea[] = [];
  if (!tableError) {
    if (latest) {
      const { data } = await supabase
        .from("channel_ideas")
        .select("*")
        .eq("batch_at", latest)
        .order("potential", { ascending: false });
      batch = (data ?? []) as ChannelIdea[];
    }
    const { data: savedData } = await supabase
      .from("channel_ideas")
      .select("*")
      .eq("status", "saved")
      .order("created_at", { ascending: false })
      .limit(30);
    saved = ((savedData ?? []) as ChannelIdea[]).filter((i) => i.batch_at !== latest);
  }

  // Did the most recent refresh attempt fail?
  const { data: lastRun } = await supabase
    .from("runs")
    .select("started_at,errors")
    .eq("job", "ideas")
    .order("started_at", { ascending: false })
    .limit(1);
  const lastError = (lastRun?.[0]?.errors as { ai?: string } | null)?.ai;

  // Headlines for the news stories ideas are based on
  const storyIds = Array.from(
    new Set([...batch, ...saved].flatMap((i) => i.based_on?.story_ids ?? [])),
  );
  const storyTitles: Record<string, string> = {};
  if (storyIds.length) {
    const { data } = await supabase.from("stories").select("id,headline").in("id", storyIds);
    for (const s of (data ?? []) as { id: string; headline: string }[]) {
      storyTitles[s.id] = s.headline;
    }
  }

  const longIdeas = batch.filter((i) => i.kind === "long");
  const shortIdeas = batch.filter((i) => i.kind === "short");

  let nextRefresh = "";
  if (latest) {
    const hrs = (new Date(latest).getTime() + REFRESH_HOURS * 3600_000 - Date.now()) / 3600_000;
    nextRefresh = hrs > 0.2 ? `next refresh in ~${Math.round(hrs)}h` : "refresh due soon";
  }

  return (
    <>
      <Header />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-5">
        <div className="flex items-baseline justify-between gap-3">
          <h1 className="text-lg font-semibold">💡 Video Ideas</h1>
          {latest && (
            <span className="text-right text-xs text-zinc-500">
              updated <TimeAgo iso={latest} /> · {nextRefresh}
            </span>
          )}
        </div>
        <p className="mt-1 text-xs text-zinc-500">
          Planned twice a day from what&apos;s trending on YouTube + today&apos;s top GTA 6
          news. Save, mark used or skip ideas — it learns from your picks.
        </p>

        {tableError ? (
          <p className="mt-6 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-300">
            The ideas table isn&apos;t set up yet. Run{" "}
            <code className="text-amber-200">supabase/migrations/0002_channel_ideas.sql</code> in
            the Supabase SQL editor.
          </p>
        ) : (
          <>
            {lastError && (
              <p className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
                The last refresh failed (it retries automatically within the hour). Showing the
                previous batch.
              </p>
            )}

            {!latest ? (
              <p className="mt-6 rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-8 text-center text-sm text-zinc-400">
                No ideas yet — the first batch is generated on the next collector run (within
                ~10 minutes).
              </p>
            ) : (
              <nav className="mt-4 flex gap-4 text-xs text-zinc-400">
                <a href="#long" className="hover:text-zinc-100">🎬 Long-form ({longIdeas.length})</a>
                <a href="#shorts" className="hover:text-zinc-100">📱 Shorts ({shortIdeas.length})</a>
                {saved.length > 0 && (
                  <a href="#saved" className="hover:text-zinc-100">★ Saved ({saved.length})</a>
                )}
              </nav>
            )}

            {latest && (
              <>
                <Section
                  id="long"
                  title="🎬 Long-form"
                  subtitle="8–15 min videos"
                  ideas={longIdeas}
                  storyTitles={storyTitles}
                />
                <Section
                  id="shorts"
                  title="📱 Shorts"
                  subtitle="≤ 60 sec, vertical"
                  ideas={shortIdeas}
                  storyTitles={storyTitles}
                />
              </>
            )}

            {saved.length > 0 && (
              <Section
                id="saved"
                title="★ Saved from earlier batches"
                subtitle="kept until you mark them used"
                ideas={saved}
                storyTitles={storyTitles}
                showKind
              />
            )}
          </>
        )}
      </main>
    </>
  );
}
