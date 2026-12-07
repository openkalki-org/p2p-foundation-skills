# Cluster Synthesis Brief (Move 2: "make sense of the Encyclopedia material")

Reader: an expert curator of the wiki who knows the field well. Do not explain basics. Tell the reader what *the collection* contains, how its parts relate, what is strong, where it contradicts itself, what is missing, and how recent it is. Write in plain, precise English: short sentences, no hype, no filler.

## Inputs
- Your cluster file: `<work>/<section>/clusters/<cluster>.md`. It contains digest records for every page in the cluster. PRIMARY pages are your responsibility. Secondary pages are discussed mainly in another cluster, so mention them only where they matter here.
- The P2PF thesis, for orientation: `<work>/<section>/01-move1-section-synthesis.md` (Move 1, the section page). If it doesn't exist yet, read `<work>/<section>/corpus/section.json` → `wikitext`.
- Coordinator notes: `<work>/<section>/notes-coordinator.md`.
- Full page text, when you need to check something or a digest is thin: `<work>/<section>/corpus/members.jsonl` (JSONL with `title` and `wikitext`). Use python to pull a single page. **Check the full text of every page you call a "strongest piece".** Do not fetch the web.
- Protocol and voice rules: `DIGEST_PROTOCOL.md`.

## Output → `<work>/<section>/clusters/out_<cluster>.md` (markdown)
Use exactly this structure:

```
## <Cluster title in plain words>
<1 paragraph: what is in this part of the collection. Give the number of primary pages, the mix of types, the span of source years and the span of last-edit years.>

### <Sub-theme 1> … ### <Sub-theme n>   (3–6 sub-themes)
Narrative: what the material says, who says it, and how the pages relate to each other.
Every factual claim links to the wiki page it comes from: [Page title](https://wiki.p2pfoundation.net/...).
Label the voice: **[P2PF]** = the P2P Foundation's or Michel's own framing or commentary
(signed, or the unsigned editorial voice; say "unsigned" where that applies); **[Author]** = external
authors quoted on the page; **[Analysis]** = your own interpretation. Never present an external author's view as Michel's.

### How this cluster bears on the P2PF thesis
Relate it to the three-layer model (stigmergic mutual coordination / generative markets / planning as biophysical limits), to the "second bifurcation" reading, and to contributory accounting. Where does the material support the thesis, challenge it, or leave it untested? (Mostly [Analysis], anchored in pages.)

### Strongest pieces
5–10 bullets: [Title](url) — why it matters (1 line). Choose them for substance and relevance, not for length.

### Contradictions and tensions inside the collection
Bullets. Show both sides with links.

### Gaps and recency
What is missing. Over- and under-represented areas. Recency: when sources were published and when pages were last edited. What looks stale.

### Curation notes for the wiki
Duplicates, stubs, AI-generated text that is not clearly labelled, misattributions, typos, and pages that are in the category but off-topic (or the reverse). Short bullets with links.

### Reading list entries
8–15 entries, strongest first:
- [Title](url) — *type*, Author(s), year (or "n.d."). 1–2 sentence annotation. `[voice]`
```

## Rules
- **Do not invent anything.** If something is unclear, write "unclear". Use only page titles and URLs that appear in the cluster file; copy them exactly.
- Length: about 1,200–2,200 words plus the reading list.
- Before finishing, re-read your output once to check two things: that every link comes from the cluster file, and that every voice label is correct.
- Final reply: the output path, a word count, and the 3 most important insights in 3 lines.

---
## Worked example: addendum used for the Housing section (adapt when a section has a curator pre-selection)
- The section page contains a curated pre-selection: the **"Categorized Housing Entries"** and "Additional Categories" tables on [Category:Housing](https://wiki.p2pfoundation.net/Category:Housing#Topical_Directory). Use it as the backbone. Clusters H1–H3 follow its columns: Concepts & Practices; Place-Specific; Movements & Projects + People + Articles/Books/Media. Inside each column, group the pages into 3–6 *thematic* sub-themes of your own: CLTs, co-ops (limited-equity / fully mutual), cohousing, co-living, commons law, anti-displacement and squatting, municipal policy, finance, self-build and open-source construction, energy, temporary use, crypto/DAO, Global South, and so on.
- Also judge the pre-selection itself. Is the column assignment sensible? Are there misfiled or off-topic entries? Which pages matter most?
- **H4 = the pages in Category:Housing that are NOT in the pre-selection.** Say what they are, whether some of them should be added to the pre-selection (name them), and which are off-topic or stubs. Treat the section page's Introduction links as signals of the editor's priorities.
- There is no single P2PF "thesis" for housing comparable to the Mutual Coordination one. The P2PF framing comes from the section intro (commons-based housing investment / OASA land trust at TDF; Commons Law for Housing (Saki Bailey); non-market approaches; neighbourhood commons) and from general P2PF concepts (commons, open cooperativism, partner state, cosmo-localism, protocol co-ops). Signed P2PF commentary is very rare in this section. Say so instead of inventing it.
- In "How this cluster bears on the P2PF thesis", read *thesis* as: the commons-based transition of housing (de-commodification of land and housing; commons governance; the role of state and city; and links to mutual coordination and contributory/patient finance).
