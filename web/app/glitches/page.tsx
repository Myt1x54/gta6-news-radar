import Header from "@/components/Header";
import GlitchesBrowser from "@/components/GlitchesBrowser";
import { createClient } from "@/lib/supabase/server";
import { VIDEO_LINKS_SELECT, withVideos } from "@/lib/videos";
import { DEFAULT_GLITCH_FILTERS, GLITCH_VIEWS, type GlitchFilters } from "@/lib/glitches";
import type { GlitchListItem } from "@/lib/types";

export const dynamic = "force-dynamic";

const BASE_COLUMNS =
  "slug,kind,category,title,summary,effect,code,requirements,status,status_note,last_tested,status_changed_at,confidence,place,user_status,first_listed";
const LIST_COLUMNS = `${BASE_COLUMNS},region,video_id,origin,${VIDEO_LINKS_SELECT}`;

type SP = Promise<Record<string, string | undefined>>;

function readFilters(sp: Record<string, string | undefined>): GlitchFilters {
  const pick = <T extends string>(v: string | undefined, allowed: readonly T[], d: T): T =>
    v && (allowed as readonly string[]).includes(v) ? (v as T) : d;
  return {
    view: pick(sp.view, GLITCH_VIEWS.map((v) => v.key), DEFAULT_GLITCH_FILTERS.view),
    q: (sp.q ?? "").slice(0, 100),
    category: (sp.category ?? "").slice(0, 40),
    tried: pick(sp.tried, ["any", "todo", "tried"] as const, "any"),
    sort: pick(sp.sort, ["tested", "comments", "az", "confidence"] as const, "tested"),
    video: sp.video === "true",
  };
}

export default async function GlitchesPage({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const supabase = await createClient();
  const first = await supabase.from("glitches").select(LIST_COLUMNS).limit(2000);
  let data: unknown = first.data;
  let error = first.error;
  if (error && /video_links|yt_videos|region|video_id/.test(error.message)) {
    // Migration 0007 not run yet: show the page without videos.
    const plain = await supabase.from("glitches").select(BASE_COLUMNS).limit(2000);
    ({ data, error } = plain);
  }
  const items = withVideos<GlitchListItem>(data);

  return (
    <>
      <Header />
      <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-5">
        <h1 className="text-xl font-semibold">⚡ GTA 6 Glitches &amp; Tricks</h1>
        <p className="mt-1 max-w-2xl text-sm text-zinc-400">
          Every glitch, cheat code and hidden trick found so far: what it does, whether it still works on
          the latest update, and exactly how to do it. Patch status is re-checked daily.
        </p>

        {error ? (
          <p className="mt-6 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-300">
            The glitches table isn&apos;t set up yet. Run{" "}
            <code className="text-amber-200">supabase/migrations/0004_glitches.sql</code> in the Supabase SQL
            editor.
          </p>
        ) : items.length === 0 ? (
          <p className="mt-6 rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-8 text-center text-sm text-zinc-400">
            Nothing loaded yet — the first sync fills this in within a few minutes.
          </p>
        ) : (
          <div className="mt-5">
            <GlitchesBrowser initialItems={items} initialFilters={readFilters(sp)} />
          </div>
        )}

        <p className="mt-10 text-[11px] leading-relaxed text-zinc-500">
          Compiled from outlet tests and player reports, each credited on its page; patch status follows the
          LeoniHub glitch tracker. New glitches are picked up daily from the tracker, LeoniHub&apos;s tips page
          and GTA 6 news headlines — headline-only finds are marked “Reported” until tested. Videos come from
          YouTube: an AI watches them to write down the location and steps, and reads the newest comments to see
          whether players say it still works (comment text isn&apos;t stored, only the counts). Cheat codes are cross-checked against two independent lists. Write-ups are
          our own — follow the source links for the originals.
        </p>
      </main>
    </>
  );
}
