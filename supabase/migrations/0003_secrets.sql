-- ============================================================================
-- GTA 6 News Radar - migration 0003: GTA 6 secrets (Secrets tab)
--
-- Easter eggs, paranormal / scary events and hidden secrets, each with where
-- it is, what you need to trigger it, a location picture and its sources.
-- Run once in the Supabase SQL editor.
-- ============================================================================

create table if not exists secrets (
    id                  bigint generated always as identity primary key,
    slug                text not null unique,
    title               text not null,
    -- source taxonomy: secret, reference, callback, cameo, collectible,
    -- vehicle, music, tip, other  (plus 'paranormal' for curated entries)
    category            text not null default 'other',
    is_paranormal       boolean not null default false,   -- paranormal / scary / horror
    scare_level         int check (scare_level between 0 and 3),  -- 0 none .. 3 terrifying
    summary             text,                              -- our own short description
    reward              text,
    steps               jsonb,                             -- ordered list of steps
    requirements        jsonb,                             -- {time, chapter, character, alone, vehicle, weather, items, other}
    region              text,
    region_inferred     boolean not null default false,  -- area guessed from map neighbours (~90% accurate)
    place               text,
    where_text          text,
    map_x               real,                              -- YANIS map coords (everyeasteregg CRS)
    map_y               real,
    images              jsonb,                             -- [{url, kind: map|photo, credit, credit_url}]
    sources             jsonb,                             -- [{url, site, title}]
    confirmed_count     int not null default 1,
    verification        text not null default 'single_source'
                        check (verification in ('confirmed', 'single_source', 'disputed', 'rumour')),
    verification_notes  text,                              -- what sources disagree on
    -- raw source text: AI input only, never shown in the UI (we show our own
    -- rewritten summary/steps instead of republishing the source's writing)
    raw_what            text,
    raw_where           text,
    raw_how             text,
    origin              text not null default 'everyeasteregg'
                        check (origin in ('everyeasteregg', 'curated')),
    source_url          text,
    source_modified     date,                              -- sitemap lastmod, to re-sync changes
    first_listed        date,
    enriched_at         timestamptz,                       -- when AI wrote summary/steps/requirements
    user_status         text not null default 'todo'
                        check (user_status in ('todo', 'found', 'skipped')),
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

create index if not exists secrets_category_idx on secrets (category);
create index if not exists secrets_paranormal_idx on secrets (is_paranormal);
create index if not exists secrets_region_idx on secrets (region);
create index if not exists secrets_first_listed_idx on secrets (first_listed desc);

alter table secrets enable row level security;

drop policy if exists secrets_authenticated_all on secrets;
create policy secrets_authenticated_all on secrets
    for all to authenticated using (true) with check (true);
