-- 0007_youtube_sources.sql — YouTube as a source for glitches, tricks AND secrets.
-- One video can now cover many entries (e.g. "11 easter eggs you missed"), each
-- at its own timestamp, so videos and links live in two tables.
-- Replaces glitch_videos from 0006 (it was never filled). Safe to re-run.

drop table if exists glitch_videos;

create table if not exists yt_videos (
    video_id            text primary key,
    topic               text not null check (topic in ('glitch', 'trick', 'secret')),
    title               text not null,
    channel             text,
    channel_id          text,
    published_at        timestamptz,
    duration_s          int,
    views               bigint,
    likes               bigint,
    comment_count       bigint,
    thumbnail_url       text,
    is_compilation      boolean not null default false,
    -- Gemini watched it: raw result (items found, places, steps, timestamps)
    analysis            jsonb,
    analyzed_at         timestamptz,
    analysis_model      text,
    -- comment check (single-glitch videos): counts only, comment text is never stored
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
    platform_notes      text,
    comments_summary    text,
    comments_checked_at timestamptz,
    scam_risk           boolean not null default false,
    scam_note           text,
    proposed_name       text,
    status              text not null default 'active'
                        check (status in ('active', 'rejected')),
    reject_reason       text,
    raw_description     text,          -- AI input only, never shown
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

-- Which entry a video shows, and WHERE in the video.
create table if not exists video_links (
    id                  bigint generated always as identity primary key,
    video_id            text not null references yt_videos (video_id) on delete cascade,
    glitch_slug         text references glitches (slug) on delete cascade,   -- glitches + tricks
    secret_slug         text references secrets (slug) on delete cascade,
    start_s             int,           -- where this entry starts in the video
    name                text,          -- what the video calls it
    summary             text,
    place               text,
    region              text,
    location_how        text,
    location_at_s       int,           -- second where the spot is shown/named
    location_confidence text,          -- high = named on screen/said, low = described
    steps               jsonb,         -- [{at_s, text}]
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now(),
    check ((glitch_slug is null) <> (secret_slug is null)),
    unique (video_id, glitch_slug),
    unique (video_id, secret_slug)
);

create index if not exists video_links_glitch_idx on video_links (glitch_slug);
create index if not exists video_links_secret_idx on video_links (secret_slug);
create index if not exists yt_videos_topic_idx on yt_videos (topic, status);

-- Secrets found on YouTube; best video per secret.
alter table secrets drop constraint if exists secrets_origin_check;
alter table secrets add constraint secrets_origin_check
    check (origin in ('everyeasteregg', 'curated', 'gtascoop', 'youtube'));
alter table secrets add column if not exists video_id text;

alter table yt_videos enable row level security;
alter table video_links enable row level security;
drop policy if exists yt_videos_authenticated_all on yt_videos;
create policy yt_videos_authenticated_all on yt_videos
    for all to authenticated using (true) with check (true);
drop policy if exists video_links_authenticated_all on video_links;
create policy video_links_authenticated_all on video_links
    for all to authenticated using (true) with check (true);
