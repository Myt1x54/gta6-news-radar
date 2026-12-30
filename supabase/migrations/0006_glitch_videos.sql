-- 0006_glitch_videos.sql — YouTube glitch videos: location from the video
-- itself (Gemini watches it), and "does it still work?" from the comments.
-- Run in the Supabase SQL editor (safe to re-run).

-- Glitches found only on YouTube.
alter table glitches drop constraint if exists glitches_origin_check;
alter table glitches add constraint glitches_origin_check
    check (origin in ('curated', 'tracker', 'news', 'youtube'));

alter table glitches add column if not exists region       text;   -- map area (same keys as secrets.region)
alter table glitches add column if not exists location_how text;   -- how to get to the spot, from the video
alter table glitches add column if not exists video_id     text;   -- best video for this glitch

create table if not exists glitch_videos (
    video_id            text primary key,
    glitch_slug         text references glitches (slug) on delete set null,
    title               text not null,
    channel             text,
    channel_id          text,
    published_at        timestamptz,
    duration_s          int,
    views               bigint,
    likes               bigint,
    comment_count       bigint,
    thumbnail_url       text,
    -- what the video shows (Gemini watched it): place, region, location_at_s,
    -- steps [{at_s, text}], needs, effect, platforms, works_in_video
    analysis            jsonb,
    analyzed_at         timestamptz,
    analysis_model      text,
    -- what the comments say (counts only; comment text is never stored)
    verdict             text not null default 'unknown'
                        check (verdict in ('works', 'mixed', 'fails', 'patched', 'fake', 'unknown')),
    works_7d            int not null default 0,
    fails_7d            int not null default 0,
    patched_7d          int not null default 0,
    works_total         int not null default 0,
    fails_total         int not null default 0,
    patched_total       int not null default 0,
    comments_read       int not null default 0,
    last_works_at       timestamptz,
    last_fails_at       timestamptz,
    platform_notes      text,          -- e.g. "fails on PS5 for several people"
    comments_summary    text,          -- one or two sentences, our own words
    comments_checked_at timestamptz,
    scam_risk           boolean not null default false,
    scam_note           text,
    proposed_name       text,          -- AI's name for a glitch we don't list yet
    status              text not null default 'active'
                        check (status in ('active', 'rejected', 'gone')),
    reject_reason       text,
    raw_description     text,          -- AI input only, never shown
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

create index if not exists glitch_videos_slug_idx on glitch_videos (glitch_slug);
create index if not exists glitch_videos_status_idx on glitch_videos (status);

alter table glitch_videos enable row level security;
drop policy if exists glitch_videos_authenticated_all on glitch_videos;
create policy glitch_videos_authenticated_all on glitch_videos
    for all to authenticated using (true) with check (true);
