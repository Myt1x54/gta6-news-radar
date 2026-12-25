"""Re-judge entries that discovery ADDED, with the current dedupe logic.

If one now turns out to be a renamed duplicate, its sources are folded into the
existing entry (counting as a confirmation) and the duplicate row is removed.

    python collector/recheck_discoveries.py            # dry run: print verdicts
    python collector/recheck_discoveries.py --apply
"""

from __future__ import annotations

import argparse
import sys

import db
from ai import dedupe
from glitches_sync import merge_sources
from secrets_sync import merged_fields

JOBS = {
    "secrets": ("secrets", "easter egg, secret or hidden event", "slug,title,summary,sources,confirmed_count,verification,origin,raw_what", None),
    "glitches": ("glitches", "glitch, trick or tip", "slug,title,summary,sources,kind,origin,raw_text", None),
}


def run(apply: bool) -> int:
    client = db.get_client()
    added = client.table("discovery_seen").select("*").eq("decision", "added").execute().data
    for job, (table, thing, cols, _) in JOBS.items():
        rows = {r["slug"]: r for r in db.get_titles(client, table, cols)}
        todo = [a for a in added if a["job"] == job and a["target_slug"] in rows]
        if not todo:
            continue
        cands = []
        for a in todo:
            row = rows[a["target_slug"]]
            pool = [
                (s, dedupe.label(r)) for s, r in rows.items()
                if s != row["slug"] and (job == "secrets" or r["kind"] == row["kind"])
            ]
            text = row.get("raw_what") or row.get("raw_text") or row.get("summary") or ""
            cands.append({"key": a["key"], "text": f"{a['title']}. {text}"[:1500],
                          "near": dedupe.nearest(a["title"], text, pool)})
        verdicts = {}
        for i in range(0, len(cands), 15):
            out, _ = dedupe.triage(thing, cands[i : i + 15])
            verdicts.update(out)
        for a in todo:
            v = verdicts.get(a["key"])
            if not v or not v.match:
                print(f"  keep   {job:8} {a['title'][:60]}")
                continue
            dup, target = rows[a["target_slug"]], rows[v.match]
            print(f"  MERGE  {job:8} {a['title'][:60]}  ->  {target['title'][:50]}")
            if not apply:
                continue
            if job == "secrets":
                fields = merged_fields(target, (dup.get("sources") or [{}])[0]) if dup.get("sources") else None
                if fields:  # one site = one confirmation; keep its other links too
                    fields["sources"] = merge_sources(fields["sources"], dup["sources"])
                    db.update_secret(client, target["slug"], fields)
            else:
                db.update_glitch(client, target["slug"],
                                 {"sources": merge_sources(target.get("sources") or [], dup.get("sources") or [])})
            client.table(table).delete().eq("slug", dup["slug"]).execute()
            client.table("discovery_seen").update(
                {"decision": "merged", "target_slug": target["slug"]}
            ).eq("key", a["key"]).execute()
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    sys.exit(run(ap.parse_args().apply))
