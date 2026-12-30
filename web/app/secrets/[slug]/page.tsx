import Link from "next/link";
import { notFound } from "next/navigation";
import Header from "@/components/Header";
import FoundToggle from "@/components/FoundToggle";
import { ScareMeter } from "@/components/SecretCard";
import VideoPanel from "@/components/VideoPanel";
import { createClient } from "@/lib/supabase/server";
import { CATEGORY_LABEL, VERIFICATION, locationText, requirementChips } from "@/lib/secrets";
import { VIDEO_DETAIL_SELECT, clock, flattenLinks, locatedOf, sortVideos } from "@/lib/videos";
import type { Secret, VideoDetail } from "@/lib/types";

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

export default async function SecretPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const supabase = await createClient();
  const { data } = await supabase.from("secrets").select("*").eq("slug", slug).maybeSingle();
  if (!data) notFound();
  const s = data as Secret;
  const { data: links } = await supabase.from("video_links").select(VIDEO_DETAIL_SELECT).eq("secret_slug", slug);
  const videos = sortVideos(flattenLinks<VideoDetail>(links), s.video_id);
  const located = locatedOf(videos);

  const v = VERIFICATION[s.verification] ?? VERIFICATION.single_source;
  const chips = requirementChips(s.requirements);
  const mapImg = s.images?.find((i) => i.kind === "map");
  const photos = (s.images ?? []).filter((i) => i.kind === "photo").slice(0, 3);
  const steps = s.steps ?? [];
  const sources = s.sources ?? [];
  const pending = !s.enriched_at && !s.summary;

  return (
    <>
      <Header />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-5">
        <Link
          href="/secrets"
          className="inline-flex min-h-11 items-center text-sm text-zinc-400 hover:text-zinc-200"
        >
          <span aria-hidden="true">←&nbsp;</span>All secrets
        </Link>

        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
          <span className="rounded-full border border-zinc-700 px-2 py-0.5 text-zinc-300">
            {s.is_paranormal ? "👻 Paranormal" : CATEGORY_LABEL[s.category] ?? "Easter egg"}
          </span>
          <span className={`rounded-full border px-2 py-0.5 ${v.style}`}>{v.label(s.confirmed_count)}</span>
          {s.is_paranormal && <ScareMeter level={s.scare_level} />}
        </div>

        <h1 className="mt-2 text-2xl font-semibold leading-tight text-zinc-50">{s.title}</h1>
        <p className="mt-1 text-sm text-zinc-400">
          <span aria-hidden="true">📍 </span>
          <span className="sr-only">Location: {locationText(s).spoken}</span>
          <span aria-hidden="true">{locationText(s).visible}</span>
        </p>
        {s.region_inferred && (
          <p className="mt-1 text-xs text-zinc-500">
            ≈ Area estimated from nearby mapped secrets — the map pin below is exact.
          </p>
        )}
        {located?.location_at_s != null && (
          <p className="mt-1 text-xs text-sky-300/90">
            <span aria-hidden="true">▶ </span>The spot is shown in the video below at {clock(located.location_at_s)}.
          </p>
        )}
        <p className="mt-1 text-xs text-zinc-500">{v.help}</p>

        <div className="mt-4">
          <FoundToggle slug={s.slug} status={s.user_status} size="lg" />
        </div>

        {/* Location pictures */}
        <div className="mt-5 space-y-4">
          {mapImg && (
            <figure className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={mapImg.url}
                alt={mapImg.alt ?? `Map showing where ${s.title} is`}
                width={640}
                height={360}
                className="h-auto w-full"
              />
              <figcaption className="px-3 py-2 text-[11px] text-zinc-500">
                The yellow square marks the spot. {mapImg.credit}
              </figcaption>
            </figure>
          )}
          {photos.length > 0 && (
            <div>
              <h2 className="mb-2 text-sm font-semibold text-zinc-200">In-game footage</h2>
              <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {photos.map((p) => (
                  <li key={p.url}>
                    <a
                      href={p.credit_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group block overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900 focus-visible:outline-2 focus-visible:outline-emerald-400"
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={p.url}
                        alt={p.alt ?? `Guide video for ${s.title}`}
                        width={480}
                        height={360}
                        loading="lazy"
                        className="aspect-video h-auto w-full object-cover"
                      />
                      <span className="flex items-center justify-between px-3 py-2 text-xs text-zinc-400">
                        <span>{p.credit}</span>
                        <span className="text-emerald-400 group-hover:text-emerald-300">
                          Watch<span className="sr-only"> (opens YouTube in a new tab)</span>
                          <span aria-hidden="true"> ↗</span>
                        </span>
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {videos.length > 0 && <VideoPanel videos={videos} kind="secret" />}

        {pending ? (
          <p className="mt-6 rounded-lg border border-zinc-800 bg-zinc-900/40 px-4 py-3 text-sm text-zinc-300">
            The step-by-step write-up for this one is still being prepared (it appears within a
            couple of hours of a new find). Until then, use the sources below.
          </p>
        ) : (
          <>
            {s.summary && (
              <Section id="what" title="What it is">
                <p className="text-sm leading-relaxed text-zinc-300">{s.summary}</p>
              </Section>
            )}

            <Section id="need" title="What you need">
              {chips.length > 0 ? (
                <ul className="space-y-2">
                  {chips.map((c, i) => (
                    <li key={i} className="flex gap-3 rounded-lg bg-zinc-900/60 px-3 py-2 text-sm text-zinc-200">
                      <span aria-hidden="true">{c.icon}</span>
                      <span>{c.label}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-zinc-400">No special requirements reported — go any time.</p>
              )}
            </Section>

            {steps.length > 0 && (
              <Section id="how" title="How to do it">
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

            {s.reward && (
              <Section id="reward" title="Reward">
                <p className="text-sm text-zinc-300">🎁 {s.reward}</p>
              </Section>
            )}
          </>
        )}

        {s.where_text && (
          <Section id="where" title="Where exactly">
            <p className="text-sm leading-relaxed text-zinc-300">{s.where_text}</p>
          </Section>
        )}

        {s.verification_notes && (
          <Section id="disputes" title="⚠ What sources disagree on">
            <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm leading-relaxed text-rose-200">
              {s.verification_notes}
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
