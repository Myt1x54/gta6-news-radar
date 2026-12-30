import Header from "@/components/Header";
import SecretsBrowser from "@/components/SecretsBrowser";
import { createClient } from "@/lib/supabase/server";
import { VIDEO_LINKS_SELECT, withVideos } from "@/lib/videos";
import { DEFAULT_FILTERS, VIEWS, type Filters } from "@/lib/secrets";
import type { SecretListItem } from "@/lib/types";

export const dynamic = "force-dynamic";

const BASE_COLUMNS =
  "slug,title,category,is_paranormal,scare_level,summary,requirements,region,region_inferred,place,where_text,images,verification,confirmed_count,user_status,first_listed";
const LIST_COLUMNS = `${BASE_COLUMNS},video_id,${VIDEO_LINKS_SELECT}`;

type SP = Promise<Record<string, string | undefined>>;

function readFilters(sp: Record<string, string | undefined>): Filters {
  const pick = <T extends string>(v: string | undefined, allowed: readonly T[], d: T): T =>
    v && (allowed as readonly string[]).includes(v) ? (v as T) : d;
  return {
    view: pick(sp.view, VIEWS.map((v) => v.key), DEFAULT_FILTERS.view),
    q: (sp.q ?? "").slice(0, 100),
    region: (sp.region ?? "").slice(0, 60),
    status: pick(sp.status, ["any", "todo", "found", "skipped"] as const, "any"),
    night: sp.night === "true",
    sort: pick(sp.sort, ["newest", "az", "sources", "scariest"] as const, "newest"),
  };
}

export default async function SecretsPage({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const supabase = await createClient();
  const first = await supabase
    .from("secrets")
    .select(LIST_COLUMNS)
    .order("first_listed", { ascending: false })
    .limit(2000);
  let data: unknown = first.data;
  let error = first.error;
  if (error && /video_links|yt_videos|video_id/.test(error.message)) {
    // Migration 0007 not run yet: show the page without videos.
    const plain = await supabase.from("secrets").select(BASE_COLUMNS).order("first_listed", { ascending: false }).limit(2000);
    ({ data, error } = plain);
  }

  const items = withVideos<SecretListItem>(data);

  return (
    <>
      <Header />
      <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-5">
        <h1 className="text-xl font-semibold">🔦 GTA 6 Secrets</h1>
        <p className="mt-1 max-w-2xl text-sm text-zinc-400">
          Every paranormal event, easter egg and hidden secret reported so far — where it is,
          what you need to trigger it, and who found it. Updated daily as players discover more.
        </p>

        {error ? (
          <p className="mt-6 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-300">
            The secrets table isn&apos;t set up yet. Run{" "}
            <code className="text-amber-200">supabase/migrations/0003_secrets.sql</code> in the
            Supabase SQL editor.
          </p>
        ) : items.length === 0 ? (
          <p className="mt-6 rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-8 text-center text-sm text-zinc-400">
            No secrets loaded yet — the first sync fills this in within a few minutes.
          </p>
        ) : (
          <div className="mt-5">
            <SecretsBrowser initialItems={items} initialFilters={readFilters(sp)} />
          </div>
        )}

        <p className="mt-10 text-[11px] leading-relaxed text-zinc-500">
          Entries are compiled from Every Easter Egg and GTA Scoop (checked daily for new finds), plus
          our own research, each credited on its page. Finds listed by both count as confirmed. Location
          maps: YANIS v18 by YANIS &amp; the GTA VI Mapping Community (CC BY 4.0), via Every Easter
          Egg. Summaries are written for this dashboard; follow the source links for the originals.
        </p>
      </main>
    </>
  );
}
