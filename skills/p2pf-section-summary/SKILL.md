---
name: p2pf-section-summary
description: >
  Summarise a whole section of the P2P Foundation Wiki (a curated Category page plus
  all its member pages) into a faithful executive summary. Fetches the category page and
  every member page into a local corpus, converts wikitext to plain-text batches for
  page-by-page digesting, and guides the agent through a two-move synthesis (section as
  curated by the editors, then the full encyclopedia of pages), a theme map and a reading
  list. Use when asked to summarise, map, review or brief someone on a P2P Foundation Wiki
  category/section (e.g. "Mutual Coordination", "Housing"). No API key needed.
license: Apache-2.0
compatibility: Python 3.8+, network access (wiki is behind Cloudflare; uses cloudscraper)
metadata:
  version: "0.3.0"
  author: "OpenKalki"
  last-updated: "2026-12-07"
allowed-tools: Read Write Bash(python3 *) Bash(pip install cloudscraper mwparserfromhell requests) Bash(pip install -r requirements.txt)
---

# P2PF Section Summary

## Overview

A *section* of the P2P Foundation Wiki is a Category page: an editor-curated introduction
with headings and hand-picked links, plus every page tagged with that category (often
200–500 pages). This skill turns a section into a reviewable research product:

| Step | Tool | Output |
|------|------|--------|
| 1. Fetch | `scripts/fetch_section.py` | `corpus/section.json`, `members.jsonl`, `manifest.json` |
| 2. Prepare | `scripts/prepare_batches.py` | `batches/index.jsonl`, `batch_NN.md` (plain text) |
| 3. Digest | agent (per page) | `digests/batch_NN.jsonl` — one structured record per page |
| 4. Aggregate | `scripts/aggregate_digests.py` | `stats.json`, `themes/<theme>.md`, `all_digests.jsonl` |
| 5. Figures | `scripts/theme_map.py` | `figures/theme-network.svg` (+ `-mobile`), `recency.svg`, `type-mix.svg` |
| 6. Synthesise | agent | `00-executive-summary.md` … `04-reading-list.md` |
| 7. Check links | `scripts/check_wiki_links.py` | JSON report of missing pages / bad `#anchors` |

Faithfulness beats eloquence: every claim in the summary must be traceable to a page.

## When to Use

- "Summarise the *Mutual Coordination* section of the P2P Foundation Wiki"
- "What does the P2PF wiki collect on housing? Give me a briefing / reading list"
- Auditing a category: coverage gaps, recency, whose voice dominates (P2PF vs. quoted authors)

For a single article use `p2p-wiki-read`; for discovering categories use `p2p-wiki-categories`.

## Prerequisites

```bash
pip install -r requirements.txt   # requests, cloudscraper, mwparserfromhell
```
- **No API key needed.** The wiki is behind Cloudflare: the scripts use `cloudscraper` with its
  default browser User-Agent. Do **not** set a custom User-Agent (Cloudflare returns 403).
- Be polite: the fetcher batches 50 titles per call and sleeps between calls (`--sleep`, default 1.5 s).
  A 250-page section takes ~8 API calls.

## Quick Steps

### 1. Fetch the section corpus
```bash
python3 scripts/fetch_section.py --category "Housing" --out work/housing/corpus --include-linked
```
`--category` is the name without the `Category:` prefix. `--include-linked` also fetches article
pages linked from the category page body that are not category members (the curated extras).

```json
{
 "category": "Housing",
 "fetched_at": "2026-12-06T19:11:34+00:00",
 "section_wikitext_chars": 7779,
 "section_headings": 2,
 "section_links": 162,
 "category_members": 251,
 "linked_non_members_requested": 3,
 "pages_written": 254,
 "missing": [],
 "api_calls": 8
}
```
Each `members.jsonl` row: `title, pageid, touched, last_rev, length, wikitext, categories,
in_category, linked_from_section` (+ `redirected_from` when reached through a redirect).

### 2. Prepare plain-text batches
```bash
python3 scripts/prepare_batches.py --corpus work/housing/corpus --out work/housing/batches \
    --max-chars 7000 --batch-chars 120000
```
```json
{"pages": 254, "batches": [{"file": "work/housing/batches/batch_01.md", "pages": 52, "chars": 117547}]}
```
(Abridged: `batches` has one entry per batch file.)
- Wikitext → plain text (headings kept as `## …`, templates/refs/category tags dropped,
  `[url label]` → `label <url>`).
- Pages longer than `--max-chars` are truncated to head (75 %) + tail (25 %) with a
  `[... TRUNCATED n chars ...]` marker.
- `index.jsonl` gives per-page metadata: `type_guess` (book, podcast, webcast/video, person, report,
  article, encyclopedia/concept, project/initiative, concept/other), `years_min/max` (years mentioned),
  `n_urls`, `first_url`, `mentions_bauwens_or_p2pf`, `in_category`, `linked_from_section`.

### 3. Digest every page
Read each `batch_NN.md` and write `digests/batch_NN.jsonl`, one JSON object per page (every page,
including stubs): `title, url, type, authors, year, summary, key_claims, voice (p2pf|other|mixed),
p2pf_commentary, themes, stance, geography, substance (1–3), truncated, notes`.
Do not invent authors or years — use `null` and explain in `notes`. Batches can be digested in
parallel by sub-agents. Validate each file:
```bash
python3 -c "import json,sys;[json.loads(l) for l in open(sys.argv[1])]" digests/batch_01.jsonl
```

### 4. Aggregate the digests
```bash
python3 scripts/aggregate_digests.py --section-dir work/housing
```
Joins `digests/batch_*.jsonl` with `batches/index.jsonl` (last edit date, pageid, in-category flags)
and writes `stats.json` (counts by theme, type, voice, substance, source decade, last-edit year; top
25 theme pairs; duplicates; pages without a digest), one dossier per theme in `themes/` (every page,
strongest first, with summary, claims and P2PF commentary) and `all_digests.jsonl`. Themes are
lower-cased, parenthetical glosses dropped, de-duplicated per page. The dossiers are the working
material for Move 2; cite the counts in `stats.json`.
```json
{"pages": 254, "missing_digests": [], "duplicates": [], "by_theme": [["housing-cooperatives", 71], ["municipal-public-policy", 70]]}
```
(Abridged.) A malformed digest line stops the run with `file:line` on stderr (exit 1).

### 5. Draw the figures (SVG)
```bash
python3 scripts/theme_map.py --section-dir work/housing [--top-edges 40]
```
Static, self-contained SVG (no JS, no external fonts/images; prints well), wiki-like palette,
deterministic layout. Text is measured with DejaVu Sans metrics (the widest common `sans-serif`
fallback), so wrapped captions stay inside the canvas in every renderer. Written to `figures/`:
- `theme-network.svg` — themes on a circle, node area ∝ pages, curved edges for themes tagged on
  the same page (width ∝ shared pages, only the strongest `--top-edges`), grouped and coloured by
  cluster, plus a legend and the 8 strongest pairs. Grouping: `--theme-groups FILE` ({theme: group})
  if given; else `clusters/primary_map.json` ({page title: cluster}; a theme joins the cluster holding
  most of its pages); else automatic co-occurrence communities (greedy modularity).
  Ad-hoc `other:*` themes are not drawn unless `--include-other`.
- `theme-network-mobile.svg` — 420 px wide companion for phones: themes as bars per cluster plus the
  strongest pairs, same colours. Don't embed it yourself: the site-builder serves `foo-mobile.svg`
  automatically on small screens (`<picture>`) wherever `foo.svg` is embedded.
- `recency.svg` — pages by year of last edit, stacked by voice (P2PF / mixed / other).
- `type-mix.svg` — pages by type, horizontal bars.

The JSON output lists the figures with ready-made markdown, e.g.
`![Theme co-occurrence network](figures/theme-network.svg)`; add an optional caption as the image
title: `![alt](figures/theme-network.svg "Figure 1. …")`. Paste them into `03-theme-map.md`.

### 6. Synthesise (two moves)
Write markdown files into the section directory:

| File | Content |
|------|---------|
| `00-executive-summary.md` | 1–2 pages for a busy reader: key findings, what is distinctive, gaps |
| `01-move1-section-synthesis.md` | **Move 1** — the section *as curated*: the category page's introduction, headings and link order |
| `02-move2-encyclopedia.md` | **Move 2** — *all* pages, clustered by theme/stance into encyclopedia-style entries |
| `03-theme-map.md` | themes × stances, clusters, timeline (tables) |
| `04-reading-list.md` | essential → further reading → stubs, with wiki links |
| `meta.json` | `{"title": "...", "wiki_category_url": "...", "generated": "YYYY-MM-DD"}` |

Conventions: start each file with a `# Title`; use `##`/`###` headings (they drive the table of
contents); link wiki pages as `[[Page Title]]` or full `https://wiki.p2pfoundation.net/...` URLs;
cite counts from the digests ("87 of 251 pages…"); embed figures from `figures/` with relative paths.

### 7. Check the wiki links
```bash
python3 scripts/check_wiki_links.py work/housing/0*.md --strict
```
Checks every `[[Page]]`, `[[Page#Anchor|label]]` and `https://wiki.p2pfoundation.net/...` link
(outside code fences) against the live API: page exists (redirects followed) and `#anchor` matches a
section of the target page. Reports `missing_pages`, `missing_links` (file + line), `bad_anchors`,
`redirects`. Report-only by default (exit 0); `--strict` exits 1 when anything is missing.

## Method

The method behind steps 3 and 6. It has been tested on the *Mutual Coordination* (about 500 pages)
and *Housing* (about 250 pages) sections of the wiki.

### Principles
1. **Read everything, then summarise.** Digest every page one at a time before any synthesis. Never sample.
2. **Keep three voices apart.** Label every substantive statement:
   - **[P2PF]**: the P2P Foundation's or Michel Bauwens' own text. Say whether it is signed or comes from the
     unsigned editorial voice.
   - **[Author]**: external authors excerpted on wiki pages. Inclusion on the wiki is not endorsement.
   - **[Analysis]**: your own inference.

   Most wiki pages are excerpts, and a "Discussion" heading often holds external text.
3. **Every claim links to its source page**, and every quote must appear in that page's wikitext.
4. **No invention.** Write "unclear" or null. Report AI-generated passages on the wiki (ChatGPT, DeepSeek, Grok)
   as such, and check them against their sources: they sometimes distort them.
5. **Avoid absolutes.** "Only", "always", "never", "no page" and "no case" must survive a search of the corpus
   for counter-examples. In practice most errors are overstatements of this kind, and the curator's own
   texts often hold the counter-example.

### Move 1: the section page as curated
Read the whole category page: its introduction, any key hypothesis, frameworks, timeline, tables, projects,
quotes, resource lists and any "Encyclopedia of Key Topics". Write the state of the field *as the page
frames it*:
- core thesis
- schools and frameworks
- historical reading
- live implementations
- open debates
- what is missing, including the page's own inconsistencies

If the page has no written thesis (for example, it is only link tables), say so. Infer the framing only from
what was selected, and label it [Analysis].

### Move 2: the encyclopedia material
1. **Digest.** Write one record per page, following `references/DIGEST_PROTOCOL.md`: type, authors, year,
   summary, key claims, **voice**, P2PF commentary, 2–4 themes from a fixed vocabulary, stance, geography,
   substance (1–3) and notes. Write a section-specific theme vocabulary *before* digesting. Batches of about
   110k characters work well. Digest them in parallel, one sub-agent per batch, and check that each output
   has exactly one line per `PAGE:` marker.
2. **Aggregate** (`aggregate_digests.py`) and **cluster.** Group the themes into 4–6 clusters that follow the
   section's own logic. If the curator has made a pre-selection, use its columns as the clusters and add one
   cluster for the pages left outside it.
3. **Synthesise each cluster** with one analyst per cluster, following `references/CLUSTER_BRIEF.md`:
   - what the cluster holds, with counts and date spans
   - 3–6 sub-themes
   - how it bears on the section's thesis
   - its strongest pieces (re-read each one in full)
   - contradictions
   - gaps and recency
   - curation notes for the wiki
   - reading-list entries
4. **Write the cross-cutting part yourself:**
   - the shape of the collection (counts by voice, type, substance and recency)
   - 6–8 findings across clusters
   - gaps
   - a short curation agenda

### Deliverables per section
| File | What it holds |
|------|---------------|
| `00-executive-summary.md` | One page (about 900–1,000 words): the state of the field as framed, 6 findings, tensions, what is missing, 3–4 actions |
| `01-move1-section-synthesis.md` | Move 1 |
| `02-move2-encyclopedia.md` | Part I (cross-cutting) + Part II (clusters) |
| `03-theme-map.md` | Figures and tables: thesis layers or pre-selection columns against themes, and recency |
| `04-reading-list.md` | "Start here" (about 12) + full annotated list by cluster, with voice tags |

### Quality gates (do not skip)
1. **Links.** Run `check_wiki_links.py --strict` on every document and keep the JSON log. Only state link
   counts that the log reproduces.
2. **Quotes.** Check every quote in the executive summary against the page's wikitext with a script.
3. **Independent fact-check.** Give a fresh sub-agent the summaries and the local corpus, with no access to
   earlier reviews. Ask it to grade every claim HIGH, MED or LOW, recompute the numbers and hunt for
   counter-examples to absolutes. Apply the fixes *everywhere the claim recurs* (summary, Moves, maps,
   overview). Repeat until it reports 0 HIGH and 0 MED.
4. **Typical misses found by fact-checkers (check these yourself first).**
   - Quotes clipped mid-sentence, especially the curator's own words.
   - "Left out of the pre-selection" when the page *is* reachable through a one-line pointer stub or a redirect.
   - Dating a curator's list by content instead of by page IDs and edit dates.
   - Quotes taken from a source that the page's own authors disown.
   - "Only/none" claims that are true of a cluster but not of the whole corpus.
   - AI-generated summaries on the wiki that reverse what the source says.
5. **Stopping rule.** After two fresh rounds with 0 HIGH and 0 MED, recheck only the sentences you changed.
6. **Counting.** Category member titles can include redirects. Report distinct pages and footnote the
   difference (for example, 438 titles = 437 pages because one title redirects to another member).

### Effort
For a 500-page section expect about 20 API calls, 20 digest batches, 5 cluster syntheses and 2 fact-check
rounds: a few hours of wall-clock time with 6–8 parallel agents.

## Arguments

### `fetch_section.py`
| Argument | Required | Description |
|----------|----------|-------------|
| `--category` | Yes | Category name without prefix, e.g. `"Mutual Coordination"` |
| `--out` | Yes | Output directory for the corpus |
| `--include-linked` | No | Also fetch non-member article pages linked from the category page |
| `--sleep` | No | Seconds between API calls (default 1.5; increased on retries) |

### `prepare_batches.py`
| Argument | Required | Description |
|----------|----------|-------------|
| `--corpus` | Yes | Directory produced by `fetch_section.py` |
| `--out` | Yes | Output directory for `index.jsonl` and `batch_NN.md` |
| `--max-chars` | No | Per-page text limit before head+tail truncation (default 7000) |
| `--batch-chars` | No | Approximate characters per batch file (default 120000) |

### `aggregate_digests.py`
| Argument | Required | Description |
|----------|----------|-------------|
| `--section-dir` | Yes | Section work dir with `digests/` (and `batches/index.jsonl`) |

### `theme_map.py`
| Argument | Required | Description |
|----------|----------|-------------|
| `--section-dir` | Yes | Section work dir with `all_digests.jsonl` |
| `--top-edges` | No | Strongest co-occurrence edges to draw (default 40) |
| `--max-themes` | No | Draw at most this many (largest) themes (default 40) |
| `--primary-map` / `--no-clusters` | No | Override / ignore `clusters/primary_map.json` |
| `--theme-groups` | No | JSON `{theme: group}` for explicit grouping |
| `--grouping` | No | `auto` (default: map, else co-occurrence communities) or `size` (no groups) |
| `--include-other` | No | Fold ad-hoc `other:*` themes into one node |
| `--title`, `--out`, `--digests` | No | Section title, output dir (default `figures/`), input override |

### `check_wiki_links.py`
| Argument | Required | Description |
|----------|----------|-------------|
| `files` | Yes | One or more markdown files |
| `--sleep` | No | Seconds between API calls (default 1.5) |
| `--strict` | No | Exit 1 if any page or anchor is missing |

All scripts print JSON to stdout, progress/warnings/errors to stderr, and exit 1 on failure.
`aggregate_digests.py` and `theme_map.py` are offline and need only the standard library.

## Edge Cases

- **Cloudflare 403**: retry later; never add a custom User-Agent. The fetcher retries 4× with backoff.
- **Redirects**: followed; the target page records `redirected_from`.
- **Missing pages** (red links): listed in `manifest.json` → `missing`, not written.
- **Many categories per page**: `prop=categories` continuation is followed and merged.
- **Subcategories** (ns 14) are not descended into; run the skill on them separately if needed.
- **Very large sections** (>1000 pages): increase `--batch-chars` or digest batches in parallel.
- **Years** are any 4-digit 1950–2029 mention in the wikitext — an indication of recency, not a publication date.

## References

- [P2P Foundation Wiki](https://wiki.p2pfoundation.net/)
- [MediaWiki API: Categorymembers](https://www.mediawiki.org/wiki/API:Categorymembers)
- [MediaWiki API: Revisions](https://www.mediawiki.org/wiki/API:Revisions)
- [mwparserfromhell](https://mwparserfromhell.readthedocs.io/)
