-- 0005_second_sources.sql — second discovery sources + source-health alerts.
-- Run in the Supabase SQL editor (safe to re-run).

-- Secrets can now also come from GTA Scoop's easter-egg index.
alter table secrets drop constraint if exists secrets_origin_check;
alter table secrets add constraint secrets_origin_check
    check (origin in ('everyeasteregg', 'curated', 'gtascoop'));

-- Glitches can now also come from news headlines (our own news feed).
alter table glitches drop constraint if exists glitches_origin_check;
alter table glitches add constraint glitches_origin_check
    check (origin in ('curated', 'tracker', 'news'));

-- Every candidate a discovery source offered, and what we decided, so each one
-- is judged by the AI only once (added / merged into an existing entry / rejected).
create table if not exists discovery_seen (
    key         text primary key,          -- e.g. 'scoop:the-skunk-ape', 'news:<url hash>'
    job         text not null,             -- 'secrets' | 'glitches'
    decision    text not null check (decision in ('added', 'merged', 'rejected')),
    target_slug text,                      -- the row it became / was merged into
    title       text,
    seen_at     timestamptz not null default now()
);

alter table discovery_seen enable row level security;
drop policy if exists discovery_seen_authenticated_all on discovery_seen;
create policy discovery_seen_authenticated_all on discovery_seen
    for all to authenticated using (true) with check (true);
