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
"""Turn a fetched section corpus (from fetch_section.py) into readable plain-text batches
for page-by-page digesting by an LLM agent.

For every page it:
  * converts wikitext to plain text (keeps headings as '## ...', drops templates/refs/tables markup)
  * guesses a page type from categories/title (book, article, webcast, podcast, person, report,
    project, encyclopedia/concept, quote ...)
  * lists external source URLs and 4-digit years mentioned (for recency analysis)
  * flags whether the page contains explicit Michel Bauwens / P2P Foundation commentary
  * truncates very long pages (head + tail) to --max-chars

Outputs in --out:
  index.jsonl   metadata per page (no text)
  batch_NN.md   plain-text batches of roughly --batch-chars characters

Usage:
  python3 prepare_batches.py --corpus ./corpus --out ./batches [--max-chars 7000] [--batch-chars 120000]
"""
import argparse
import json
import os
import re
import sys

try:
    import mwparserfromhell as mwp
except ImportError:  # pragma: no cover
    print(json.dumps({"error": "mwparserfromhell not installed: pip install mwparserfromhell"}), file=sys.stderr)
    sys.exit(1)

WIKI = "https://wiki.p2pfoundation.net/"

TYPE_RULES = [  # (type, category names that imply it)
    ("book", {"Books"}),
    ("podcast", {"Podcasts"}),
    ("webcast/video", {"Webcasts", "Videos"}),
    ("person", {"Bios", "People"}),
    ("report", {"Reports", "Research"}),
    ("article", {"Articles", "Essays"}),
    ("encyclopedia/concept", {"Encyclopedia"}),
]


def page_url(title):
    return WIKI + title.replace(" ", "_")


def guess_type(p, text):
    cats = set(p.get("categories", []))
    for t, names in TYPE_RULES:
        if cats & names:
            return t
    head = text[:600].lower()
    if re.search(r"\b(book|isbn)\b", head):
        return "book"
    if re.search(r"\b(project|platform|network|cooperative|protocol|dao)\b", p["title"].lower()):
        return "project/initiative"
    if re.search(r"\barticle\b|\bby [A-Z]", text[:400]):
        return "article"
    return "concept/other"


def to_text(wt):
    code = mwp.parse(wt)
    for t in code.filter_templates(recursive=False):
        try:
            code.remove(t)
        except ValueError:
            pass
    txt = str(code)
    txt = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", txt, flags=re.S)
    txt = re.sub(r"\[\[Category:[^\]]*\]\]", "", txt)
    txt = re.sub(r"^(=+)\s*(.*?)\s*=+\s*$", lambda m: "#" * (len(m.group(1)) + 1) + " " + m.group(2), txt, flags=re.M)
    txt = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", txt)  # [[a|b]] -> b
    txt = re.sub(r"<[^>]+>", "", txt)  # strip HTML tags BEFORE adding <url> markers below
    txt = re.sub(r"\[(https?://\S+)\s+([^\]]*)\]", r"\2 <\1>", txt)  # [url label] -> label <url>
    txt = re.sub(r"'{2,}", "", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def main():
    ap = argparse.ArgumentParser(description="Prepare digest batches from a section corpus.")
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-chars", type=int, default=7000)
    ap.add_argument("--batch-chars", type=int, default=120000)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    pages = [json.loads(l) for l in open(os.path.join(a.corpus, "members.jsonl"))]
    pages.sort(key=lambda p: p["title"].lower())
    idx, batches, cur, cur_len = [], [], [], 0
    for p in pages:
        wt = p.get("wikitext", "")
        text = to_text(wt)
        full_len = len(text)
        if full_len > a.max_chars:
            keep = a.max_chars
            text = text[: int(keep * 0.75)] + "\n\n[... TRUNCATED " + str(full_len - keep) + " chars ...]\n\n" + text[-int(keep * 0.25):]
        urls = re.findall(r"https?://[^\s\]|<>]+", wt)
        years = sorted({int(y) for y in re.findall(r"\b(19[5-9]\d|20[0-2]\d)\b", wt)})
        mb = bool(re.search(r"Michel Bauwens|Bauwens:|P2P Foundation", wt))
        meta = {
            "title": p["title"], "url": page_url(p["title"]), "pageid": p["pageid"],
            "last_rev": p.get("last_rev"), "chars": full_len,
            "type_guess": guess_type(p, text), "categories": p.get("categories", []),
            "in_category": p.get("in_category"), "linked_from_section": p.get("linked_from_section"),
            "n_urls": len(urls), "first_url": urls[0] if urls else None,
            "years_min": years[0] if years else None, "years_max": years[-1] if years else None,
            "mentions_bauwens_or_p2pf": mb,
        }
        idx.append(meta)
        block = (f"\n\n=================== PAGE: {p['title']}\nURL: {meta['url']}\n"
                 f"type_guess: {meta['type_guess']} | pageid: {p['pageid']} | last_rev: {meta['last_rev']} | "
                 f"years: {meta['years_min']}-{meta['years_max']} | cats: {', '.join(meta['categories'][:12])}\n"
                 f"---\n{text}\n")
        if cur and cur_len + len(block) > a.batch_chars:
            batches.append(cur)
            cur, cur_len = [], 0
        cur.append(block)
        cur_len += len(block)
    if cur:
        batches.append(cur)

    with open(os.path.join(a.out, "index.jsonl"), "w") as f:
        for m in idx:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    summary = []
    for i, b in enumerate(batches, 1):
        fn = os.path.join(a.out, f"batch_{i:02d}.md")
        with open(fn, "w") as f:
            f.write("".join(b))
        summary.append({"file": fn, "pages": len(b), "chars": sum(map(len, b))})
    print(json.dumps({"pages": len(idx), "batches": summary}, indent=1))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as e:
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}), file=sys.stderr)
        sys.exit(1)
