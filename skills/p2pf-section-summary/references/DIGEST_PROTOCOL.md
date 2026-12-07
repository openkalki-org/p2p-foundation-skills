# Page Digest Protocol (p2pf-section-summary)

Goal: one faithful, structured digest record per wiki page, so the coordinator can cluster
and synthesise a whole wiki section. **Faithfulness beats eloquence. Do not invent anything.**
If something is unclear (author, year, who is speaking), say so in `notes` and use null.

## Input
`<work>/<section>/batches/batch_NN.md` — plain-text pages,
each starting with `=================== PAGE: <title>` + URL + metadata line. Long pages are
truncated (head + tail); flag `"truncated": true` if you see the TRUNCATED marker.
You may fetch the full page if truly essential, but normally do not (wiki is Cloudflare-protected;
if you must, use python `cloudscraper` against api.php with default UA, max 1 call/2s).

## Output
`<work>/<section>/digests/batch_NN.jsonl` — ONE JSON object
per line, one line per page in the batch (every page, including stubs). Write the file when the
batch is done (or append page by page). Validate with
`python3 -c "import json;[json.loads(l) for l in open(F)]"`.

Fields:
```json
{
 "title": "exact page title",
 "url": "https://wiki.p2pfoundation.net/...",
 "type": "book|article|report|podcast|webcast/video|person|project/initiative|concept|quote|software|event|other",
 "authors": ["source author(s) as stated on the page, or []"],
 "year": 2019,              // publication year of the underlying source if stated, else null
 "summary": "2-3 sentences: what this page says/is. Plain, faithful.",
 "key_claims": ["1-3 short claims, attributed implicitly to `voice`"],
 "voice": "p2pf|other|mixed",   // p2pf = P2P Foundation / Michel Bauwens' own framing or commentary
                                 // other = quoted/excerpted external author(s); mixed = both present
 "p2pf_commentary": "paraphrase of any explicit Michel Bauwens / P2PF editorial comment, else null",
 "themes": ["2-4 from the section's theme vocabulary below; add 'other:<label>' if none fits"],
 "stance": "short tag for the coordination logic advocated, e.g. 'market', 'central planning', 'cybernetic planning', 'democratic planning', 'stigmergic/p2p', 'commons/cooperative', 'crypto/protocol', 'state/policy', 'hybrid', 'descriptive' ",
 "geography": "country/region if place-specific, else null",
 "substance": 3,            // 3 = substantial content / key text; 2 = useful excerpt; 1 = stub/link/bio-only
 "truncated": false,
 "notes": "uncertainties, contradictions with other pages, anything odd (or null)"
}
```

How to tell the voice: most pages are excerpts of external sources (`Description`, `Excerpt`,
`Source` sections with a named author → **other**). Sections headed `Discussion`, `Contextual Quote`
chosen by the editor, or text explicitly signed "Michel Bauwens" / "P2P Foundation" / "we at P2PF"
→ **p2pf**. Unsigned editorial framing on the page by the wiki editor → treat as p2pf but say
"unsigned editorial framing" in notes. Do not attribute an external author's view to Michel.

## Theme vocabulary — Mutual Coordination
historical-governance-evolution · chinese-hybrid-model · corporate-planning · soviet-cybernetic-planning ·
left-cybernetics-cybersyn · socialist-calculation-debate (incl. calculation in kind) · neotraditional ·
big-data-ai-coordination · market-mechanisms · planning-critique-or-defense · democratic-participatory-planning ·
stigmergy-emergent-coordination · contributory-value-accounting (OVN, REA, ValueFlows, P2P accounting) ·
crypto-protocol-coordination (blockchain, DAOs, tokens) · mutual-credit-commitment-pooling ·
ecological-thresholds-accounting · cosmo-local-bioregional · state-governance-politics ·
workers-self-management · civilizational-theory · peer-production-commons · fiction-misc

## Theme vocabulary — Housing
community-land-trusts · housing-cooperatives (limited-equity, mutual, fully mutual) · cohousing-collaborative ·
co-living · housing-commons-law · tenant-anti-displacement-squatting · municipal-public-policy ·
housing-finance (patient capital, revolving funds, crowdfunding) · self-build-open-source-construction ·
energy-sustainable-housing · temporary-use · digital-platforms-dao-blockchain · homelessness ·
global-south · land-ownership-land-value · hospitality-sharing (FairBnB, Embassy)
