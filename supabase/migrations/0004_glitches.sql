-- 0004_glitches.sql — Glitches & Tricks tab.
-- One row per glitch, official cheat, gameplay trick, known bug or debunked claim.
-- Run in the Supabase SQL editor (safe to re-run).

create table if not exists glitches (
    id                  bigint generated always as identity primary key,
    slug                text not null unique,
    kind                text not null default 'glitch'
                        check (kind in ('glitch', 'cheat', 'trick', 'bug', 'fake')),
    category            text not null default 'other',     -- money, vehicles, combat, police, ...
    title               text not null,

    -- our write-up (own words)
    summary             text,
    effect              text,                              -- what you get out of it
    steps               jsonb not null default '[]'::jsonb,
    requirements        jsonb not null default '{}'::jsonb, -- same shape as secrets.requirements
    warning             text,                              -- risks / caveats
    code                text,                              -- cheat button sequence
    unlock              text,                              -- how a cheat is unlocked
    place               text,

    -- does it still work?
    status              text not null default 'reported'
                        check (status in ('works', 'reported', 'patched', 'fake',
                                          'bug_fixed', 'bug_open', 'official')),
    status_note         text,                              -- e.g. "Tested by GamesRadar on 21 Dec"
    last_tested         date,
    status_changed_at   timestamptz,
    confidence          text not null default 'single'
                        check (confidence in ('several', 'single', 'official', 'disputed', 'contradicted')),
    notes               text,                              -- where sources disagree

    images              jsonb not null default '[]'::jsonb,
    sources             jsonb not null default '[]'::jsonb,

    -- provenance
    origin              text not null default 'curated' check (origin in ('curated', 'tracker')),
    source_key          text unique,                       -- tracker item id, for status sync
    raw_text            text,                              -- tracker text, AI input only (never shown)
    enriched_at         timestamptz,
    first_listed        date,

    user_status         text not null default 'todo'
                        check (user_status in ('todo', 'tried', 'skipped')),
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

create index if not exists glitches_kind_idx on glitches (kind);
create index if not exists glitches_status_idx on glitches (status);

alter table glitches enable row level security;

drop policy if exists glitches_authenticated_all on glitches;
create policy glitches_authenticated_all on glitches
    for all to authenticated using (true) with check (true);
