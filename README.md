# P2P Foundation Skills

Portable agent skills, in SKILL.md format, that let AI coding agents read, search, explore and summarise the
[P2P Foundation Wiki](https://wiki.p2pfoundation.net/). The wiki is a large open knowledge base on peer-to-peer
practices, the commons, commons-based peer production, open cooperativism and post-capitalist transitions.

- License: Apache-2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE))
- Repository: https://github.com/openkalki-org/p2p-foundation-skills
- Version: 0.3.0

## Credit

All content these skills work with belongs to the **P2P Foundation Wiki**. The wiki was founded by
**Michel Bauwens** and has been built over many years by its editors and contributors. This toolkit is an
independent, unofficial helper: it reads the wiki's public pages through the standard MediaWiki API. Please
cite the wiki and its pages when you use what these skills return.

## Skills

| Skill | What it does | Script |
|---|---|---|
| [`p2p-wiki-search`](skills/p2p-wiki-search/SKILL.md) | Full-text search of the wiki | `search_wiki.py` |
| [`p2p-wiki-read`](skills/p2p-wiki-read/SKILL.md) | Read an article as plain text or wikitext, with its sections | `read_article.py` |
| [`p2p-wiki-categories`](skills/p2p-wiki-categories/SKILL.md) | List categories and their member pages | `browse_categories.py` |
| [`p2p-wiki-explore`](skills/p2p-wiki-explore/SKILL.md) | Random pages, recent changes, wiki statistics | `explore_wiki.py` |
| [`p2pf-section-summary`](skills/p2pf-section-summary/SKILL.md) | Summarise a whole wiki section (a curated `Category:` page plus all its pages) into a sourced executive summary, theme map and reading list | `fetch_section.py`, `prepare_batches.py`, `aggregate_digests.py`, `theme_map.py`, `check_wiki_links.py` |

Every script uses `argparse`, prints JSON to stdout and writes errors to stderr, and needs no API key.

## Quick start

```bash
git clone https://github.com/openkalki-org/p2p-foundation-skills.git
cd p2p-foundation-skills
pip install -r requirements.txt          # requests, cloudscraper, mwparserfromhell

python3 skills/p2p-wiki-search/scripts/search_wiki.py --query "commons-based peer production" --limit 5
python3 skills/p2p-wiki-read/scripts/read_article.py --title "Peer Production License"
python3 skills/p2p-wiki-categories/scripts/browse_categories.py --category "Commons"
python3 skills/p2p-wiki-explore/scripts/explore_wiki.py --stats
```

To use a skill with an AI coding agent, point the agent at the skill's `SKILL.md`. It explains when to use
the skill, which commands to run and what the output looks like.

## The section-summary method

`p2pf-section-summary` turns one section of the wiki into a reviewable research brief. A section is a curated
category page with an editor's introduction, plus every page tagged with that category, often 200–500 pages.
It works in **two moves**:

1. **Move 1: the section page as curated.** What the editors' introduction, frameworks, tables and link lists
   say about the state of the field.
2. **Move 2: the encyclopedia material.** Every member page is digested one by one into a structured record:
   summary, key claims, voice, themes, date and substance. The records are then clustered by theme and
   synthesised. The synthesis covers what the collection contains, how its parts relate, its strongest pieces,
   its contradictions, its gaps and how recent it is.

Principles:
- Every claim links to the wiki page it comes from.
- Three voices are kept apart: the P2P Foundation's own framing, external authors quoted on the wiki, and the
  compiler's own analysis.
- Nothing is invented.
- Absolute claims ("only", "none") are checked against the corpus.
- Links are verified against the live wiki, and summaries go through an independent fact-check before they are used.

Outputs per section: an executive summary, a Move 1 synthesis, a Move 2 synthesis, a theme map (static SVG
figures) and an annotated reading list. See the skill's [SKILL.md](skills/p2pf-section-summary/SKILL.md) and
[references/](skills/p2pf-section-summary/references/) for the full protocol.

Example sections the method has been tested on:
- [Category:Mutual Coordination](https://wiki.p2pfoundation.net/Category:Mutual_Coordination), about 500 pages
- [Category:Housing](https://wiki.p2pfoundation.net/Category:Housing), about 250 pages

```bash
python3 skills/p2pf-section-summary/scripts/fetch_section.py --category "Housing" --out work/housing/corpus --include-linked
python3 skills/p2pf-section-summary/scripts/prepare_batches.py --corpus work/housing/corpus --out work/housing/batches
# ... digest each batch with references/DIGEST_PROTOCOL.md, one AI worker per batch ...
python3 skills/p2pf-section-summary/scripts/aggregate_digests.py --section-dir work/housing
python3 skills/p2pf-section-summary/scripts/theme_map.py --section-dir work/housing
# ... cluster and synthesise with references/CLUSTER_BRIEF.md, then write the summaries ...
python3 skills/p2pf-section-summary/scripts/check_wiki_links.py work/housing/0*.md --strict
```

## Polite API use and Cloudflare

The wiki is a volunteer-run public resource. Please treat it gently:
- Scripts use the public MediaWiki API (`https://wiki.p2pfoundation.net/api.php`). The section fetcher
  batches up to 50 titles per request and waits between calls (`--sleep`, default 1.5 s), so a 500-page
  section needs only about 20 requests.
- The wiki sits behind a Cloudflare challenge, so plain HTTP clients often get `403`. The scripts use
  [`cloudscraper`](https://pypi.org/project/cloudscraper/) with its **default** browser User-Agent. Setting
  a custom User-Agent string triggers the 403 again.
- Cache what you fetch, and do not run fetches in tight loops.

## Tests

```bash
pip install pytest
python3 -m pytest -q
```

The tests are mocked, so they need no network access.

## Repository layout

```
skills/<skill>/SKILL.md        skill definition (frontmatter + instructions)
skills/<skill>/scripts/        self-contained Python CLI scripts
skills/p2pf-section-summary/references/   digest protocol and cluster-synthesis brief
docs/                          MediaWiki API notes
examples/                      example outputs
tests/                         unit tests (mocked)
```

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Copyright 2026 OpenKalki. Licensed under the Apache License, Version 2.0. Content retrieved from the
P2P Foundation Wiki remains subject to the wiki's own terms and licences.
