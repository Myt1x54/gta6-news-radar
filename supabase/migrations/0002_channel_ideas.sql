-- ============================================================================
-- GTA 6 News Radar - migration 0002: channel video ideas (Ideas tab)
--
-- Batches of long-form + Shorts ideas generated ~twice a day from YouTube
-- trends + top news stories. Run once in the Supabase SQL editor.
-- ============================================================================

create table if not exists channel_ideas (
    id              bigint generated always as identity primary key,
    batch_at        timestamptz not null,           -- all ideas of one run share this
    kind            text not null check (kind in ('long', 'short')),
    title           text not null,
    hook            text,
    angle           text,
    outline         jsonb,                          -- list of beats
    why_now         text,
    potential       int check (potential >= 0 and potential <= 10),
    based_on        jsonb,                          -- {"trends": [...], "story_ids": [...]}
    status          text not null default 'new'
                    check (status in ('new', 'saved', 'used', 'skipped')),
    ai_model_used   text,
    created_at      timestamptz not null default now()
);

create index if not exists channel_ideas_batch_idx on channel_ideas (batch_at desc);
create index if not exists channel_ideas_status_idx on channel_ideas (status);

alter table channel_ideas enable row level security;

drop policy if exists channel_ideas_authenticated_all on channel_ideas;
create policy channel_ideas_authenticated_all on channel_ideas
    for all to authenticated using (true) with check (true);
