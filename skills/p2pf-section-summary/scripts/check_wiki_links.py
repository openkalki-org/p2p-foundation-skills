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
"""Verify every P2P Foundation Wiki link in markdown files against the live wiki API.

Finds both link styles used by the summaries:
  * markdown links to full URLs   [label](https://wiki.p2pfoundation.net/Page_Title#Anchor)
  * wiki-style links              [[Page Title]], [[Page Title#Anchor|label]]
(links inside fenced code blocks are ignored) and checks that each page exists (following
redirects) and that each #anchor matches a section heading of the target page.

Uses cloudscraper (the wiki is behind Cloudflare; default browser User-Agent), batches of
50 titles per query, a polite sleep between calls and 4 retries with backoff.

Usage:
  python3 check_wiki_links.py 00-executive-summary.md 04-reading-list.md [--sleep 1.5] [--strict]

Prints JSON to stdout:
  {"files": n, "links": n, "checked": n_titles, "missing_pages": [...],
   "missing_links": [{"file", "line", "title"}], "bad_anchors": [{"file", "line", "page", "anchor"}],
   "redirects": {from: to}, "api_calls": n}
Exit 0 when the check ran (report-only); with --strict, exit 1 if any page or anchor is missing.
Exit 1 on errors (unreadable file, API failure), message on stderr.

Not to be confused with the site-builder's check_site.py, which verifies relative links
inside an already built HTML site.
"""
import argparse
import json
import re
import sys
import time
import urllib.parse

try:
    import cloudscraper
except ImportError:  # pragma: no cover
    sys.stderr.write("error: python package 'cloudscraper' is required (pip install cloudscraper)\n")
    sys.exit(1)

API = "https://wiki.p2pfoundation.net/api.php"
# Page part allows balanced parentheses: MediaWiki titles such as Foo_(bar) are common.
URL_LINK_RE = re.compile(
    r"\]\(\s*<?(https?://wiki\.p2pfoundation\.net/"
    r"((?:[^()\s#>]|\([^()\s]*\))+)"
    r"(?:#((?:[^()\s>]|\([^()\s]*\))*))?)>?(?:\s+\"[^\"]*\")?\s*\)")
WIKILINK_RE = re.compile(r"\[\[([^\[\]|#]*)(?:#([^\[\]|]*))?(?:\|[^\[\]]*)?\]\]")
FENCE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.S | re.M)
NON_ARTICLE_PATHS = ("api.php", "load.php", "images/", "skins/", "resources/")


class CheckError(Exception):
    pass


def anchor_of(line):
    """MediaWiki section anchor for a heading line (HTML5 anchors: spaces -> underscores)."""
    line = re.sub(r"<[^>]+>", "", line)
    line = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)
    return line.strip().replace(" ", "_")


def norm_anchor(a):
    return (a or "").strip().replace(" ", "_")


def title_from_url_path(path):
    """'Peer_Production' / 'index.php?title=Peer_Production&oldid=1' -> 'Peer Production' (None to skip)."""
    if path.startswith(NON_ARTICLE_PATHS):
        return None
    if path.startswith("index.php"):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        if "title" not in q:
            return None
        path = q["title"][0]
    elif path.startswith("wiki/"):
        path = path[5:]
    t = urllib.parse.unquote(path).replace("_", " ").strip()
    return t or None


def blank_fences(text):
    """Replace fenced code blocks by blank lines (keeps line numbers stable)."""
    return FENCE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def extract(paths):
    """Return [(file, line, title, fragment_or_None)] for every wiki link in the files."""
    links = []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                text = blank_fences(f.read())
        except OSError as e:
            raise CheckError("cannot read %s: %s" % (p, e))
        for m in URL_LINK_RE.finditer(text):
            title = title_from_url_path(m.group(2))
            if title:
                frag = urllib.parse.unquote(m.group(3)) if m.group(3) else None
                links.append((p, text.count("\n", 0, m.start()) + 1, title, frag))
        for m in WIKILINK_RE.finditer(text):
            title = m.group(1).replace("_", " ").strip().lstrip(":").strip()  # [[:Category:X]] -> link
            if title:
                links.append((p, text.count("\n", 0, m.start()) + 1, title, m.group(2) or None))
    return links


class Wiki:
    def __init__(self, sleep=1.5):
        self.s = cloudscraper.create_scraper()
        # NB: do not override User-Agent -- Cloudflare 403s non-browser UAs
        self.sleep = sleep
        self.calls = 0

    def get(self, **params):
        params.setdefault("format", "json")
        params.setdefault("formatversion", "2")
        err = None
        for attempt in range(4):
            if self.calls:
                time.sleep(self.sleep * (attempt + 1))
            self.calls += 1
            try:
                r = self.s.get(API, params=params, timeout=60)
                if r.status_code == 200:
                    return r.json()
                err = "HTTP %s" % r.status_code
            except Exception as e:  # network / JSON (Cloudflare HTML) errors
                err = str(e)
        raise CheckError("API failed after retries: %s (action=%s)" % (err, params.get("action")))


def check(links, wiki):
    titles = sorted({t for _, _, t, _ in links})
    exists, redirects, normalized = {}, {}, {}
    for i in range(0, len(titles), 50):
        d = wiki.get(action="query", titles="|".join(titles[i:i + 50]), redirects="1")
        q = d.get("query", {})
        for n in q.get("normalized", []):
            normalized[n["from"]] = n["to"]
        for r in q.get("redirects", []):
            redirects[r["from"]] = r["to"]
        for pg in q.get("pages", []):
            exists[pg["title"]] = not pg.get("missing") and not pg.get("invalid")

    def resolve(t):
        t = normalized.get(t, t)
        return redirects.get(t, t)

    missing = sorted({t for t in titles if not exists.get(resolve(t), False)})
    missing_links = sorted(({"file": p, "line": ln, "title": t} for p, ln, t, _ in links if t in missing),
                           key=lambda d: (d["file"], d["line"], d["title"]))

    bad_anchors = []
    frag_pages = sorted({resolve(t) for _, _, t, f in links if f and exists.get(resolve(t))})
    for page in frag_pages:
        d = wiki.get(action="parse", page=page, prop="sections")
        secs = d.get("parse", {}).get("sections", [])
        anchors = {norm_anchor(s.get("anchor")) for s in secs} | {anchor_of(s.get("line", "")) for s in secs}
        for p, ln, t, f in links:
            if f and resolve(t) == page and norm_anchor(f) not in anchors:
                bad_anchors.append({"file": p, "line": ln, "page": page, "anchor": f})

    shown_redirects = {}
    for t in titles:
        n = normalized.get(t, t)
        if n in redirects:
            shown_redirects[t] = redirects[n]
    return {"links": len(links), "checked": len(titles), "missing_pages": missing,
            "missing_links": missing_links, "bad_anchors": bad_anchors, "redirects": shown_redirects}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check P2P Foundation Wiki links (pages + #anchors) in markdown files.")
    ap.add_argument("files", nargs="+", help="markdown files to check")
    ap.add_argument("--sleep", type=float, default=1.5, help="seconds between API calls (default 1.5)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any page or anchor is missing")
    a = ap.parse_args(argv)
    try:
        links = extract(a.files)
        wiki = Wiki(sleep=a.sleep)
        out = check(links, wiki) if links else {"links": 0, "checked": 0, "missing_pages": [],
                                                "missing_links": [], "bad_anchors": [], "redirects": {}}
    except CheckError as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    out = dict({"files": len(a.files)}, **out, api_calls=wiki.calls)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if out["missing_pages"] or out["bad_anchors"]:
        sys.stderr.write("%d missing page(s), %d bad anchor(s)\n" % (len(out["missing_pages"]), len(out["bad_anchors"])))
        if a.strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
