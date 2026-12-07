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
"""Fetch a P2P Foundation Wiki section (a curated Category page) into a local corpus.

Collects:
  * the category page itself (wikitext + section outline)
  * every member page of the category (wikitext, latest revision timestamp, pageid)
  * optionally, every page linked from the category page body that is not a member
    ("curated links" -- the hand-picked material on the section page)

Output (in --out directory):
  section.json      category page: wikitext, sections, outbound links
  members.jsonl     one JSON object per page: title, pageid, touched, length,
                    wikitext, categories, in_category (bool), linked_from_section (bool)
  manifest.json     counts, missing pages, timestamps

Prints a JSON summary to stdout. Polite: batches of up to 50 titles, sleep between calls.
Cloudflare protects the wiki, so cloudscraper is used instead of plain requests.

Usage:
  python3 fetch_section.py --category "Mutual Coordination" --out ./corpus [--include-linked]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

try:
    import cloudscraper
except ImportError:  # pragma: no cover
    print(json.dumps({"error": "cloudscraper not installed: pip install cloudscraper"}), file=sys.stderr)
    sys.exit(1)

API = "https://wiki.p2pfoundation.net/api.php"


class Wiki:
    def __init__(self, sleep=1.5):
        self.s = cloudscraper.create_scraper()
        # NB: do not override User-Agent -- Cloudflare 403s non-browser UAs
        self.sleep = sleep
        self.calls = 0

    def get(self, **params):
        params.setdefault("format", "json")
        params.setdefault("formatversion", "2")
        for attempt in range(4):
            if self.calls:
                time.sleep(self.sleep * (attempt + 1))
            self.calls += 1
            try:
                r = self.s.get(API, params=params, timeout=60)
                if r.status_code == 200:
                    return r.json()
                err = f"HTTP {r.status_code}"
            except Exception as e:  # network / json errors
                err = str(e)
        raise RuntimeError(f"API failed after retries: {err} params={params}")


def category_members(w, cat):
    out, cont = [], {}
    while True:
        d = w.get(action="query", list="categorymembers", cmtitle=f"Category:{cat}",
                  cmlimit="500", cmprop="ids|title|timestamp", **cont)
        out += d["query"]["categorymembers"]
        if "continue" not in d:
            return out
        cont = d["continue"]


def section_page(w, cat):
    d = w.get(action="parse", page=f"Category:{cat}", prop="wikitext|sections|links")
    p = d["parse"]
    return {
        "title": p["title"],
        "pageid": p["pageid"],
        "wikitext": p["wikitext"],
        "sections": [{"level": s["level"], "line": s["line"], "index": s["index"]} for s in p["sections"]],
        "links": [l["title"] for l in p["links"] if l.get("ns") == 0 and l.get("exists", True)],
    }


def fetch_pages(w, titles):
    """Fetch wikitext for titles in batches of 50 (MediaWiki limit for content)."""
    pages = {}
    titles = list(dict.fromkeys(titles))
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        params = dict(action="query", prop="revisions|info|categories", titles="|".join(batch),
                      rvprop="content|timestamp", rvslots="main", cllimit="max", redirects="1")
        d = w.get(**params)
        q = d.get("query", {})
        # prop=categories may be continued (clcontinue) when a batch has many categories:
        # follow continuation and merge the extra categories into the first response.
        extra_cats = {}
        while "continue" in d:
            d = w.get(**params, **d["continue"])
            for p in d.get("query", {}).get("pages", []):
                extra_cats.setdefault(p.get("title"), []).extend(p.get("categories", []))
        redirects = {r["from"]: r["to"] for r in q.get("redirects", [])}
        for p in q.get("pages", []):
            if p.get("missing"):
                pages[p["title"]] = {"title": p["title"], "missing": True}
                continue
            rev = (p.get("revisions") or [{}])[0]
            pages[p["title"]] = {
                "title": p["title"],
                "pageid": p.get("pageid"),
                "touched": p.get("touched"),
                "last_rev": rev.get("timestamp"),
                "length": p.get("length"),
                "wikitext": rev.get("slots", {}).get("main", {}).get("content", ""),
                "categories": list(dict.fromkeys(
                    c["title"].replace("Category:", "", 1)
                    for c in p.get("categories", []) + extra_cats.get(p["title"], []))),
            }
        for src, dst in redirects.items():
            if dst in pages:
                pages[dst].setdefault("redirected_from", []).append(src)
        print(f"  fetched {min(i + 50, len(titles))}/{len(titles)}", file=sys.stderr)
    return pages


def main():
    ap = argparse.ArgumentParser(description="Fetch a P2P Foundation Wiki category section into a corpus.")
    ap.add_argument("--category", required=True, help='Category name without prefix, e.g. "Mutual Coordination"')
    ap.add_argument("--out", required=True, help="Output directory")
    ap.add_argument("--include-linked", action="store_true",
                    help="Also fetch article pages linked from the category page body")
    ap.add_argument("--sleep", type=float, default=1.5, help="Seconds between API calls (default 1.5)")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    w = Wiki(sleep=a.sleep)
    sec = section_page(w, a.category)
    json.dump(sec, open(os.path.join(a.out, "section.json"), "w"), ensure_ascii=False, indent=1)

    members = category_members(w, a.category)
    member_titles = [m["title"] for m in members if m.get("ns") == 0]
    linked = [t for t in sec["links"] if t not in set(member_titles)] if a.include_linked else []
    pages = fetch_pages(w, member_titles + linked)

    mset, lset = set(member_titles), set(sec["links"])
    n_written, missing = 0, []
    with open(os.path.join(a.out, "members.jsonl"), "w") as f:
        for t, p in pages.items():
            if p.get("missing"):
                missing.append(t)
                continue
            names = {t, *p.get("redirected_from", [])}
            p["in_category"] = bool(names & mset) or a.category in p.get("categories", [])
            p["linked_from_section"] = bool(names & lset)
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
            n_written += 1

    manifest = {
        "category": a.category,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "section_wikitext_chars": len(sec["wikitext"]),
        "section_headings": len(sec["sections"]),
        "section_links": len(sec["links"]),
        "category_members": len(member_titles),
        "linked_non_members_requested": len(linked),
        "pages_written": n_written,
        "missing": missing,
        "api_calls": w.calls,
    }
    json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, OSError) as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
