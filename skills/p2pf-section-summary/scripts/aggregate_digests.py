#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright 2026 OpenKalki
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Aggregate page digests (digests/batch_*.jsonl) into statistics and per-theme dossiers.

Joins digest records with batches/index.jsonl metadata from prepare_batches.py (pageid,
last_rev, in_category, linked_from_section, chars, url) and writes into --section-dir:

  stats.json          counts by theme / type / voice / substance / source decade / last-edit year,
                      plus duplicates, missing digests and the top theme co-occurrences
  themes/<theme>.md   one dossier per theme: every page (strongest first) with link, type,
                      authors, year, voice, summary, key claims, P2PF commentary
  all_digests.jsonl   merged records (digest + index metadata), input for theme_map.py

Usage:
  python3 aggregate_digests.py --section-dir work/mutual-coordination

Prints the stats as JSON to stdout; warnings and errors go to stderr. Exit 0 on success,
1 on failure (missing directory, no digests, malformed JSON line).
"""
import argparse
import collections
import glob
import json
import os
import re
import sys
from urllib.parse import quote

WIKI = "https://wiki.p2pfoundation.net/"
INDEX_FIELDS = ("pageid", "last_rev", "in_category", "linked_from_section", "chars")


class AggregateError(Exception):
    pass


def warn(msg):
    sys.stderr.write("warning: %s\n" % msg)


def norm_theme(t):
    """Lower-case, strip, drop parenthetical glosses: 'Market Mechanisms (prices)' -> 'market mechanisms'."""
    t = (t or "").strip().lower()
    return re.sub(r"\s*\(.*?\)\s*", "", t).strip() or "unthemed"


def norm_themes(themes):
    """Normalise a theme list, de-duplicated in order; never empty."""
    out = []
    for t in themes or []:
        n = norm_theme(t)
        if n not in out:
            out.append(n)
    return out or ["unthemed"]


def as_int(v):
    """Digest years/substance are usually ints but may arrive as strings; anything else -> None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+\s*", v):
        return int(v)
    return None


def page_url(title):
    return WIKI + quote(title.replace(" ", "_"), safe="/:_-.,()'!~*")


def theme_filename(theme):
    return re.sub(r"[^a-z0-9\-]+", "_", theme)[:60] + ".md"


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError as e:
                raise AggregateError("%s:%d: malformed JSON (%s)" % (path, n, e))


def load_index(section_dir):
    path = os.path.join(section_dir, "batches", "index.jsonl")
    if not os.path.exists(path):
        warn("%s not found: no metadata join, missing-digest check skipped" % path)
        return {}
    return {m["title"]: m for m in read_jsonl(path) if m.get("title")}


def load_digests(section_dir, index):
    files = sorted(glob.glob(os.path.join(section_dir, "digests", "batch_*.jsonl")))
    if not files:
        raise AggregateError("no digests found in %s" % os.path.join(section_dir, "digests"))
    recs, seen, dups = [], set(), []
    for path in files:
        for r in read_jsonl(path):
            title = r.get("title")
            if not title:
                raise AggregateError("%s: digest record without a title" % path)
            if title in seen:
                dups.append(title)
                continue
            seen.add(title)
            m = index.get(title, {})
            for k in INDEX_FIELDS:  # index metadata wins, but never blanks a digest's own value
                if m.get(k) is not None or k not in r:
                    r[k] = m.get(k)
            r["url"] = r.get("url") or m.get("url") or page_url(title)
            r["themes"] = norm_themes(r.get("themes"))
            recs.append(r)
    if dups:
        warn("%d duplicate digest(s) ignored (first kept): %s" % (len(dups), ", ".join(dups[:10])))
    missing = sorted(set(index) - seen)
    if missing:
        warn("%d page(s) in index.jsonl have no digest" % len(missing))
    return recs, dups, missing


def compute_stats(recs, dups, missing):
    C = collections.Counter

    def decade(y):
        y = as_int(y)
        return "%ds" % (y // 10 * 10) if y is not None else "unknown"

    pairs = C()
    for r in recs:
        ts = sorted(r["themes"])
        for i, x in enumerate(ts):
            for y in ts[i + 1:]:
                pairs[(x, y)] += 1
    return {
        "pages": len(recs),
        "missing_digests": missing,
        "duplicates": dups,
        "by_theme": C(t for r in recs for t in r["themes"]).most_common(),
        "by_type": C(r.get("type") for r in recs).most_common(),
        "by_voice": C(r.get("voice") for r in recs).most_common(),
        "by_substance": C(r.get("substance") for r in recs).most_common(),
        "by_source_decade": sorted(C(decade(r.get("year")) for r in recs).items()),
        "by_last_edit_year": sorted(C((r.get("last_rev") or "")[:4] or "unknown" for r in recs).items()),
        "with_p2pf_commentary": sum(1 for r in recs if r.get("p2pf_commentary")),
        "linked_from_section_page": sum(1 for r in recs if r.get("linked_from_section")),
        "theme_pairs": [[list(p), n] for p, n in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))[:25]],
    }


def dossier(theme, rs):
    rs = sorted(rs, key=lambda r: (-(as_int(r.get("substance")) or 0), -(as_int(r.get("year")) or 0), r["title"]))
    lines = ["# Theme dossier: %s (%d pages)\n" % (theme, len(rs))]
    for r in rs:
        au = ", ".join(r.get("authors") or []) or "n/a"
        lines.append(
            "## [%s](%s)\n" % (r["title"], r["url"])
            + "- type: %s | authors: %s | year: %s | voice: %s | substance: %s | stance: %s | geo: %s | "
              "last edit: %s | on section page: %s | other themes: %s\n" % (
                  r.get("type"), au, r.get("year"), r.get("voice"), r.get("substance"), r.get("stance"),
                  r.get("geography"), (r.get("last_rev") or "")[:10], r.get("linked_from_section"),
                  ", ".join(x for x in r["themes"] if x != theme))
            + "- summary: %s\n" % r.get("summary")
            + "".join("- claim: %s\n" % c for c in (r.get("key_claims") or []))
            + ("- P2PF commentary: %s\n" % r["p2pf_commentary"] if r.get("p2pf_commentary") else "")
            + ("- notes: %s\n" % r["notes"] if r.get("notes") else ""))
    return "\n".join(lines)


def aggregate(section_dir):
    if not os.path.isdir(section_dir):
        raise AggregateError("section dir not found: %s" % section_dir)
    index = load_index(section_dir)
    recs, dups, missing = load_digests(section_dir, index)
    stats = compute_stats(recs, dups, missing)

    with open(os.path.join(section_dir, "all_digests.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    tdir = os.path.join(section_dir, "themes")
    os.makedirs(tdir, exist_ok=True)
    by_theme = collections.defaultdict(list)
    for r in recs:
        for t in r["themes"]:
            by_theme[t].append(r)
    written = {}
    for t in sorted(by_theme):
        fn = theme_filename(t)
        if fn in written:
            warn("themes %r and %r share dossier file %s; the latter overwrites" % (written[fn], t, fn))
        written[fn] = t
        with open(os.path.join(tdir, fn), "w", encoding="utf-8") as f:
            f.write(dossier(t, by_theme[t]))
    stale = sorted(set(os.listdir(tdir)) - set(written))
    if stale:
        warn("themes/ contains %d file(s) not produced by this run (left untouched): %s"
             % (len(stale), ", ".join(stale[:10])))

    with open(os.path.join(section_dir, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=1, ensure_ascii=False)
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(description="Aggregate page digests into stats + theme dossiers.")
    ap.add_argument("--section-dir", required=True,
                    help="section work dir containing digests/ (and batches/index.jsonl)")
    a = ap.parse_args(argv)
    try:
        stats = aggregate(a.section_dir)
    except (AggregateError, OSError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    print(json.dumps(stats, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
