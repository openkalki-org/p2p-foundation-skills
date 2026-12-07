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
"""Draw static, self-contained SVG figures for a summarised wiki section.

Reads <section-dir>/all_digests.jsonl (from aggregate_digests.py; records with themes, type,
voice, last_rev, title ...) and, if present, <section-dir>/clusters/primary_map.json
({page title: cluster}). Writes into <section-dir>/figures/:

  theme-network.svg  themes as nodes on a circle (area ~ pages per theme), grouped and coloured
                     by cluster; curved edges join themes that co-occur on the same page
                     (width ~ number of shared pages; only the strongest --top-edges are drawn)
  recency.svg        pages by year of last edit, stacked by voice (p2pf / mixed / other)
  theme-network-mobile.svg  narrow companion for phones (themes as bars per group + strongest
                     pairs); site-builder serves it via <picture> on small screens
  type-mix.svg       pages by type (horizontal bars)

Theme grouping, in order of preference:
  1. --theme-groups FILE  ({theme: group})
  2. the primary map: each theme joins the cluster holding the plurality of its pages
  3. automatic: greedy modularity communities of the co-occurrence graph (--grouping size: none)
Ad-hoc 'other:*' themes and 'unthemed' are left out of the network unless --include-other.

Pure SVG (no JS, no external fonts or images), deterministic output, wiki-like palette.
Embed in the summary markdown as  ![Theme co-occurrence network](figures/theme-network.svg)

Usage:
  python3 theme_map.py --section-dir work/mutual-coordination [--top-edges 40] [--title "..."]
Prints a JSON summary to stdout; errors to stderr. Exit 0 on success, 1 on failure.
"""
import argparse
import collections
import html
import json
import math
import os
import sys

# Wiki-ish palette (MediaWiki / Wikimedia design colours, P2PF logo teal); see site-builder STYLE_NOTES.
TEXT, TEXT2, RULE, BORDER, BG_SOFT = "#202122", "#54595d", "#a2a9b1", "#c8ccd1", "#f8f9fa"
LINK = "#3366cc"
GROUP_COLOURS = ["#3366cc", "#14866d", "#ac6600", "#6b4ba1", "#b32424", "#006b94", "#d0569d", "#72777d"]
VOICE_COLOURS = {"p2pf": "#006b94", "mixed": "#7fb8cc", "other": "#c8ccd1", "unknown": "#eaecf0"}
VOICE_LABELS = {"p2pf": "P2PF voice", "mixed": "mixed", "other": "other authors", "unknown": "unknown"}
SERIF = "'Linux Libertine','Georgia','Times',serif"
SANS = "sans-serif"
OTHER_NODE = "other (ad hoc)"


class MapError(Exception):
    pass


def warn(msg):
    sys.stderr.write("warning: %s\n" % msg)


def esc(s):
    return html.escape(str(s), quote=True)


def f1(x):
    """Compact deterministic number formatting for coordinates."""
    s = "%.1f" % x
    return s[:-2] if s.endswith(".0") else s


# Advance widths (1/1000 em) of ASCII 32..126 in DejaVu Sans, the widest common fallback for the
# generic 'sans-serif' family (Linux browsers, cairosvg/rsvg). Measuring against the widest font keeps
# wrapped text inside the canvas everywhere; narrower fonts (Arial, Helvetica, Liberation) just leave
# a little more room on the right.
_DEJAVU_W = [318, 401, 460, 838, 636, 950, 780, 275, 390, 390, 500, 838, 318, 361, 318, 337, 636, 636, 636,
             636, 636, 636, 636, 636, 636, 636, 337, 337, 838, 838, 838, 531, 1000, 684, 686, 698, 770, 632,
             575, 775, 752, 295, 295, 656, 557, 863, 748, 787, 603, 787, 695, 635, 611, 732, 684, 989, 685,
             611, 685, 390, 337, 390, 838, 500, 500, 613, 635, 550, 635, 615, 352, 635, 634, 278, 278, 579,
             278, 974, 634, 612, 635, 635, 411, 521, 392, 634, 592, 818, 592, 592, 525, 636, 337, 636, 838]


def text_w(s, size, bold=False):
    """Rendered width of sans-serif text, using DejaVu Sans metrics (worst case; no font access needed)."""
    em = sum(_DEJAVU_W[ord(c) - 32] if 32 <= ord(c) < 127 else 838 for c in s) / 1000.0
    return size * em * (1.09 if bold else 1.0)


# --------------------------------------------------------------------------- data

def load_records(path):
    if not os.path.exists(path):
        raise MapError("digests not found: %s (run aggregate_digests.py first)" % path)
    recs = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError as e:
                raise MapError("%s:%d: malformed JSON (%s)" % (path, n, e))
            th = r.get("themes") or []
            if isinstance(th, str):
                th = [th]
            seen = []
            for t in th:
                t = str(t).strip().lower()
                if t and t not in seen:
                    seen.append(t)
            r["themes"] = seen
            recs.append(r)
    if not recs:
        raise MapError("no records in %s" % path)
    return recs


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise MapError("cannot read %s %s: %s" % (what, path, e))
    if not isinstance(d, dict):
        raise MapError("%s %s must be a JSON object" % (what, path))
    return d


def section_title(section_dir):
    for rel, key in (("meta.json", "title"), ("corpus/section.json", "title")):
        p = os.path.join(section_dir, rel)
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    t = json.load(f).get(key)
                if t:
                    return t.replace("Category:", "")
            except (OSError, ValueError, AttributeError):
                pass
    return os.path.basename(os.path.normpath(section_dir)).replace("-", " ").title()


def is_adhoc(t):
    return t.startswith("other:") or t in ("other", "unthemed")


def node_themes(r, include_other):
    out = []
    for t in r["themes"]:
        if is_adhoc(t):
            if include_other and OTHER_NODE not in out:
                out.append(OTHER_NODE)
        elif t not in out:
            out.append(t)
    return out


def theme_graph(recs, include_other, max_themes):
    counts, pairs = collections.Counter(), collections.Counter()
    per_page = [node_themes(r, include_other) for r in recs]
    for ts in per_page:
        counts.update(ts)
    keep = {t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max_themes]}
    for ts in per_page:
        ts = sorted(t for t in ts if t in keep)
        for i, a in enumerate(ts):
            for b in ts[i + 1:]:
                pairs[(a, b)] += 1
    return {t: counts[t] for t in keep}, pairs


def cluster_label(c):
    """'B-planning-tradition' -> 'B · planning tradition'."""
    c = str(c)
    if len(c) > 2 and c[1] == "-" and c[0].isalnum():
        return "%s · %s" % (c[0], c[2:].replace("-", " "))
    return c.replace("-", " ")


def groups_from_primary_map(recs, counts, pmap):
    """theme -> plurality cluster of its pages; returns (assign, purity, labels)."""
    tally = collections.defaultdict(collections.Counter)
    unmapped = 0
    for r in recs:
        c = pmap.get(r.get("title"))
        if isinstance(c, list):
            c = c[0] if c else None
        if not c:
            unmapped += 1
            continue
        for t in r["themes"]:
            key = OTHER_NODE if is_adhoc(t) else t
            if key in counts:
                tally[key][str(c)] += 1
    if unmapped:
        warn("%d page(s) not in the primary map" % unmapped)
    assign, purity = {}, {}
    for t in counts:
        if tally[t]:
            c, n = sorted(tally[t].items(), key=lambda kv: (-kv[1], kv[0]))[0]
            assign[t], purity[t] = c, round(n / sum(tally[t].values()), 2)
        else:
            assign[t], purity[t] = "unassigned", None
    return assign, purity, {c: cluster_label(c) for c in set(assign.values())}


def greedy_modularity(nodes, pairs):
    """Clauset-Newman-Moore style agglomeration (deterministic). Returns list of sets."""
    nodes = sorted(nodes)
    w = collections.defaultdict(float)
    for (a, b), n in pairs.items():
        if a in nodes and b in nodes and a != b:
            w[(a, b)] += n
            w[(b, a)] += n
    two_m = sum(w.values())
    comms = [{n} for n in nodes]
    if not two_m:
        return comms
    deg = collections.Counter()
    for (a, _), n in w.items():
        deg[a] += n

    def between(A, B):
        return sum(w.get((a, b), 0) for a in A for b in B)

    while len(comms) > 1:
        best = None
        for i in range(len(comms)):
            for j in range(i + 1, len(comms)):
                e = between(comms[i], comms[j]) / two_m
                if not e:
                    continue
                ai = sum(deg[x] for x in comms[i]) / two_m
                aj = sum(deg[x] for x in comms[j]) / two_m
                dq = 2 * (e - ai * aj)
                key = (round(dq, 12), -i, -j)
                if dq > 1e-12 and (best is None or key > best[0]):
                    best = (key, i, j)
        if best is None:
            break
        _, i, j = best
        comms[i] = comms[i] | comms[j]
        del comms[j]
    return comms


def auto_groups(counts, pairs):
    comms = greedy_modularity(list(counts), pairs)
    comms.sort(key=lambda c: (-sum(counts[t] for t in c), sorted(c)))
    assign, labels = {}, {}
    for k, c in enumerate(comms):
        gid = "G%02d" % (k + 1)
        top = sorted(c, key=lambda t: (-counts[t], t))
        labels[gid] = " / ".join(x.replace("-", " ") for x in top[:2]) + (" …" if len(top) > 2 else "")
        for t in c:
            assign[t] = gid
    return assign, labels


# --------------------------------------------------------------------------- svg helpers

def svg_open(w, h, title, desc):
    return ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'role="img" aria-labelledby="t d" font-family="%s" fill="%s">' % (w, h, w, h, esc(SANS), TEXT),
            '<title id="t">%s</title><desc id="d">%s</desc>' % (esc(title), esc(desc)),
            '<rect width="%d" height="%d" fill="#ffffff"/>' % (w, h)]


def svg_header(title, subtitle, w, y=34):
    return ['<text x="24" y="%d" font-family="%s" font-size="24" fill="#101418">%s</text>' % (y, esc(SERIF), esc(title)),
            '<line x1="24" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (y + 9, w - 24, y + 9, RULE),
            '<text x="24" y="%d" font-size="13" fill="%s">%s</text>' % (y + 29, TEXT2, esc(subtitle))]


def wrap(s, width_px, size):
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if cur and text_w(trial, size) > width_px:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def footnote(lines, x, y, w, size=11.5):
    out = []
    for para in lines:
        for ln in wrap(para, w, size):
            out.append('<text x="%s" y="%s" font-size="%s" fill="%s">%s</text>' % (f1(x), f1(y), size, TEXT2, esc(ln)))
            y += size * 1.45
    return out, y


def nice_step(vmax, max_ticks=6):
    for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if vmax / s <= max_ticks:
            return s
    return 10 ** int(math.log10(max(vmax, 1)))


# --------------------------------------------------------------------------- figures

def network_svg(sec_title, n_pages, counts, pairs, assign, labels, group_order, top_edges,
                grouping_note, n_adhoc_pages, purity):
    W = 960
    nodes = []
    for g in group_order:
        members = sorted((t for t in counts if assign[t] == g), key=lambda t: (-counts[t], t))
        nodes.extend((t, g) for t in members)
    n = len(nodes)
    gap = 1.0 if len(group_order) > 1 else 0.0
    slots = n + gap * len(group_order)
    cmax = max(counts.values())
    r_max = max(9.0, min(26.0, 2 * math.pi * 210 / max(slots, 1) * 0.42))

    def radius(t):
        return max(3.5, r_max * math.sqrt(counts[t] / cmax))

    def label(t):
        return "%s (%d)" % (t.replace("-", " "), counts[t])

    R = 210.0
    colour = {g: GROUP_COLOURS[i % len(GROUP_COLOURS)] for i, g in enumerate(group_order)}
    if "unassigned" in colour:
        colour["unassigned"] = "#a2a9b1"

    angles, slot, prev_g = {}, gap / 2.0, None
    for t, g in nodes:
        if prev_g is not None and g != prev_g:
            slot += gap
        angles[t] = -math.pi / 2 + 2 * math.pi * (slot + 0.5) / slots
        slot += 1
        prev_g = g
    # bounding box of circle + radial labels around (0, 0), then place it under the header
    xs, ys = [-R, R], [-R, R]
    for t, theta in angles.items():
        far = R + radius(t) + 6 + text_w(label(t), 12.5)
        for d, half in ((R + radius(t), radius(t)), (far, 9.0)):
            xs += [d * math.cos(theta) - half, d * math.cos(theta) + half]
            ys += [d * math.sin(theta) - half, d * math.sin(theta) + half]
    W = int(max(W, max(xs) - min(xs) + 48))
    cx = W / 2.0 - (max(xs) + min(xs)) / 2.0
    cy = 96 - min(ys)
    pos = {t: (th, cx + R * math.cos(th), cy + R * math.sin(th)) for t, th in angles.items()}

    ranked = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))
    shown = [(p, w) for p, w in ranked if p[0] in pos and p[1] in pos][:top_edges]
    total_pairs = sum(1 for p in pairs if p[0] in pos and p[1] in pos)
    wmin = min((w for _, w in shown), default=0)
    wmax = max((w for _, w in shown), default=1)

    legend_top = cy + max(ys) + 34
    body = []
    # edges, lightest first so heavy ones sit on top
    for (a, b), w in sorted(shown, key=lambda kv: (kv[1], kv[0])):
        _, x1, y1 = pos[a]
        _, x2, y2 = pos[b]
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        qx, qy = cx + (mx - cx) * 0.3, cy + (my - cy) * 0.3
        sw = 1.0 + 7.0 * ((w - wmin) / float(wmax - wmin) if wmax > wmin else 0.5)
        same = assign[a] == assign[b]
        body.append('<path d="M%s %sQ%s %s %s %s" fill="none" stroke="%s" stroke-width="%s" '
                    'stroke-opacity="%s" stroke-linecap="round"><title>%s ↔ %s: %d shared pages</title></path>'
                    % (f1(x1), f1(y1), f1(qx), f1(qy), f1(x2), f1(y2), colour[assign[a]] if same else "#8a929a",
                       f1(sw), "0.55" if same else "0.45", esc(a), esc(b), w))
    # nodes + radial labels
    for t, g in nodes:
        theta, x, y = pos[t]
        r = radius(t)
        tip = "%s: %d pages" % (t, counts[t])
        if purity and purity.get(t) is not None:
            tip += "; %d%% of them in %s" % (round(purity[t] * 100), labels[g])
        body.append('<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="0.9" stroke="#ffffff" '
                    'stroke-width="1.5"><title>%s</title></circle>' % (f1(x), f1(y), f1(r), colour[g], esc(tip)))
        d = R + r + 6
        lx, ly = cx + d * math.cos(theta), cy + d * math.sin(theta)
        deg = math.degrees(theta)
        left = math.cos(theta) < -1e-9
        body.append('<text x="%s" y="%s" dy="0.35em" font-size="12.5" text-anchor="%s" '
                    'transform="rotate(%s %s %s)">%s</text>'
                    % (f1(lx), f1(ly), "end" if left else "start", f1(deg + 180 if left else deg),
                       f1(lx), f1(ly), esc(label(t))))

    # legend (groups) | strongest pairs
    out_legend = ['<text x="24" y="%s" font-size="14" font-weight="bold">%s</text>'
                  % (f1(legend_top), "Clusters" if purity else "Groups")]
    y = legend_top + 22
    for g in group_order:
        k = sum(1 for t in counts if assign[t] == g)
        out_legend.append('<circle cx="32" cy="%s" r="7" fill="%s"/><text x="46" y="%s" dy="0.35em" font-size="12.5">'
                          '%s <tspan fill="%s">(%d theme%s)</tspan></text>'
                          % (f1(y), colour[g], f1(y), esc(labels[g]), TEXT2, k, "" if k == 1 else "s"))
        y += 21
    y_left = y
    px = W / 2.0 + 10
    out_legend.append('<text x="%s" y="%s" font-size="14" font-weight="bold">Strongest co-occurrences</text>'
                      % (f1(px), f1(legend_top)))
    y = legend_top + 22
    for (a, b), w in shown[:min(8, len(shown))]:
        s = "%s ↔ %s" % (a.replace("-", " "), b.replace("-", " "))
        lines = wrap(s, W - px - 70, 12)
        out_legend.append('<text x="%s" y="%s" dy="0.35em" font-size="12" font-weight="bold" text-anchor="end">%d</text>'
                          % (f1(px + 26), f1(y), w))
        for ln in lines:
            out_legend.append('<text x="%s" y="%s" dy="0.35em" font-size="12">%s</text>' % (f1(px + 34), f1(y), esc(ln)))
            y += 16
        y += 4
    y = max(y_left, y) + 10
    notes = ["Node area is proportional to the number of pages tagged with the theme (in brackets). "
             "Lines join themes tagged on the same page; width is proportional to the number of shared pages. "
             "Showing the %d strongest of %d co-occurring pairs; coloured lines stay within one %s, "
             "grey lines cross %s." % (len(shown), total_pairs, "cluster" if purity else "group",
                                        "clusters" if purity else "groups"),
             grouping_note]
    if n_adhoc_pages:
        notes.append("%d page%s also carry ad-hoc 'other:' themes, which are not drawn."
                     % (n_adhoc_pages, "" if n_adhoc_pages == 1 else "s"))
    fn, y = footnote(notes, 24, y + 4, W - 48)
    H = int(y + 14)
    title = "%s — theme map" % sec_title
    sub = "%d themes across %d pages: which themes share pages?" % (len(counts), n_pages)
    desc = ("Circular network of %d themes in the %s section of the P2P Foundation Wiki, grouped by %s. "
            "Largest themes: %s. Strongest co-occurrences: %s." % (
                len(counts), sec_title, "cluster" if purity else "co-occurrence group",
                ", ".join("%s (%d)" % (t, c) for t, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]),
                "; ".join("%s + %s (%d)" % (a, b, w) for (a, b), w in shown[:5])))
    parts = svg_open(W, H, title, desc) + svg_header(title, sub, W)
    parts.append('<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-dasharray="2 4"/>'
                 % (f1(cx), f1(cy), f1(R), BORDER))
    parts += body + out_legend + fn + ["</svg>"]
    return "\n".join(parts) + "\n", {"edges_shown": len(shown), "co_occurring_pairs": total_pairs}


def network_mobile_svg(sec_title, n_pages, counts, pairs, assign, labels, group_order, purity, n_pairs=8):
    """Narrow, label-first companion of theme-network.svg for phones: per group, themes as bars
    (length ~ pages), then the strongest co-occurring pairs as a list. Same data, same colours."""
    W, X, FS = 420, 16, 15
    colour = {g: GROUP_COLOURS[i % len(GROUP_COLOURS)] for i, g in enumerate(group_order)}
    if "unassigned" in colour:
        colour["unassigned"] = "#a2a9b1"
    cmax = max(counts.values())
    body, y = [], 0.0
    title_lines = wrap("%s — theme map" % sec_title, W - 2 * X, 20 * 1.08)
    for ln in title_lines:
        y += 28
        body.append('<text x="%d" y="%s" font-family="%s" font-size="20" fill="#101418">%s</text>'
                    % (X, f1(y), esc(SERIF), esc(ln)))
    y += 9
    body.append('<line x1="%d" y1="%s" x2="%d" y2="%s" stroke="%s" stroke-width="1"/>' % (X, f1(y), W - X, f1(y), RULE))
    for ln in wrap("%d themes across %d pages. Bar length = pages tagged with the theme." % (len(counts), n_pages),
                   W - 2 * X, 13.5):
        y += 19
        body.append('<text x="%d" y="%s" font-size="13.5" fill="%s">%s</text>' % (X, f1(y), TEXT2, esc(ln)))
    y += 10
    bar_max = W - 2 * X - 4
    for g in group_order:
        members = sorted((t for t in counts if assign[t] == g), key=lambda t: (-counts[t], t))
        if not members:
            continue
        y += 30
        body.append('<circle cx="%d" cy="%s" r="7" fill="%s"/>' % (X + 7, f1(y - 5), colour[g]))
        for i, ln in enumerate(wrap(labels[g], W - 2 * X - 22, 16 * 1.09)):
            body.append('<text x="%d" y="%s" font-size="16" font-weight="bold">%s</text>' % (X + 22, f1(y), esc(ln)))
            y += 20
        y -= 20
        for t in members:
            lab = "%s (%d)" % (t.replace("-", " "), counts[t])
            y += 12
            bw = max(4.0, bar_max * counts[t] / cmax)
            tip = "%s: %d pages" % (t, counts[t])
            if purity and purity.get(t) is not None:
                tip += "; %d%% of them in %s" % (round(purity[t] * 100), labels[g])
            body.append('<rect x="%d" y="%s" width="%s" height="7" rx="2" fill="%s" fill-opacity="0.85">'
                        '<title>%s</title></rect>' % (X, f1(y), f1(bw), colour[g], esc(tip)))
            for ln in wrap(lab, W - 2 * X, FS):
                y += 7 + FS + 1
                body.append('<text x="%d" y="%s" font-size="%s">%s</text>' % (X, f1(y), FS, esc(ln)))
            y += 2
    ranked = [(p, w) for p, w in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))
              if p[0] in counts and p[1] in counts][:n_pairs]
    if ranked:
        y += 38
        body.append('<text x="%d" y="%s" font-size="16" font-weight="bold">Strongest co-occurrences</text>' % (X, f1(y)))
        y += 4
        for (a, b), w in ranked:
            lines = wrap("%s ↔ %s" % (a.replace("-", " "), b.replace("-", " ")), W - 2 * X - 44, FS)
            y += 24
            body.append('<text x="%d" y="%s" font-size="%s" font-weight="bold" text-anchor="end">%d</text>'
                        % (X + 32, f1(y), FS, w))
            for i, ln in enumerate(lines):
                if i:
                    y += FS + 4
                body.append('<text x="%d" y="%s" font-size="%s">%s</text>' % (X + 44, f1(y), FS, esc(ln)))
        y += 6
    fn, y = footnote(["Number = pages on which both themes appear. Simplified view for small screens; the "
                      "full network figure shows all links between themes."], X, y + 26, W - 2 * X, size=13)
    H = int(y + 10)
    title = "%s — theme map (small-screen version)" % sec_title
    desc = "Themes of the %s section grouped by %s, as bars by number of pages, and the strongest co-occurring pairs." % (
        sec_title, "cluster" if purity else "group")
    return "\n".join(svg_open(W, H, title, desc) + body + fn + ["</svg>"]) + "\n"


def voice_of(r):
    v = (r.get("voice") or "unknown")
    return v if v in VOICE_COLOURS else "other"


def legend_row(items, x_right, y):
    """Right-aligned horizontal legend; items = [(label, colour)]."""
    out, x = [], x_right
    for lab, col in reversed(items):
        tw = text_w(lab, 12.5)
        x -= tw
        out.append('<text x="%s" y="%s" dy="0.35em" font-size="12.5">%s</text>' % (f1(x), f1(y), esc(lab)))
        x -= 18
        out.append('<rect x="%s" y="%s" width="12" height="12" fill="%s" stroke="%s" stroke-width="0.5"/>'
                   % (f1(x), f1(y - 6), col, RULE))
        x -= 16
    return out


def recency_svg(sec_title, recs):
    W, H = 960, 430
    years = collections.defaultdict(collections.Counter)
    unknown = 0
    for r in recs:
        y = (r.get("last_rev") or "")[:4]
        if y.isdigit():
            years[int(y)][voice_of(r)] += 1
        else:
            unknown += 1
    if not years:
        raise MapError("no last_rev dates in the digests (were they joined with index.jsonl?)")
    ys = list(range(min(years), max(years) + 1))
    voices = [v for v in ("p2pf", "mixed", "other", "unknown") if any(years[y][v] for y in ys)]
    totals = {y: sum(years[y].values()) for y in ys}
    vmax = max(totals.values())
    step = nice_step(vmax)
    top = int(math.ceil(vmax / float(step)) * step)
    L, Rm, T, B = 64, 24, 110, H - 62
    pw, ph = W - L - Rm, B - T
    bw = pw / len(ys)
    parts = []
    for k in range(0, top + 1, step):
        y = B - ph * k / top
        parts.append('<line x1="%d" y1="%s" x2="%d" y2="%s" stroke="%s" stroke-width="%s"/>'
                     % (L, f1(y), W - Rm, f1(y), RULE if k == 0 else "#eaecf0", "1" if k == 0 else "0.8"))
        parts.append('<text x="%d" y="%s" dy="0.35em" font-size="12" text-anchor="end" fill="%s">%d</text>'
                     % (L - 8, f1(y), TEXT2, k))
    every = 1 if len(ys) <= 24 else 2
    for i, yr in enumerate(ys):
        x0 = L + i * bw + bw * 0.14
        w = bw * 0.72
        acc = 0
        for v in voices:
            n = years[yr][v]
            if not n:
                continue
            h = ph * n / top
            parts.append('<rect x="%s" y="%s" width="%s" height="%s" fill="%s"><title>%d — %s: %d</title></rect>'
                         % (f1(x0), f1(B - ph * (acc + n) / top), f1(w), f1(h), VOICE_COLOURS[v], yr,
                            VOICE_LABELS[v], n))
            acc += n
        if acc:
            parts.append('<text x="%s" y="%s" font-size="12" text-anchor="middle" fill="%s">%d</text>'
                         % (f1(x0 + w / 2), f1(B - ph * acc / top - 5), TEXT, acc))
        if i % every == 0:
            parts.append('<text x="%s" y="%d" font-size="12" text-anchor="middle" fill="%s">%d</text>'
                         % (f1(x0 + w / 2), B + 18, TEXT2, yr))
    parts += legend_row([(VOICE_LABELS[v], VOICE_COLOURS[v]) for v in voices], W - Rm, T - 22)
    vtot = collections.Counter(voice_of(r) for r in recs)
    note = ("Year of the page's latest revision on the wiki (not the publication year of the source). "
            "Voice: P2PF = framing or commentary by Michel Bauwens / the P2P Foundation (incl. unsigned editorial "
            "framing); other = excerpts of external sources; mixed = both. Totals: %s." % ", ".join(
                "%s %d" % (VOICE_LABELS[v], vtot[v]) for v in voices))
    if unknown:
        note += " %d page%s without a revision date not shown." % (unknown, "" if unknown == 1 else "s")
    fn, y_end = footnote([note], 24, B + 40, W - 48)
    H = int(max(H, y_end + 10))
    title = "%s — how recently were pages edited?" % sec_title
    sub = "Pages by year of last edit, stacked by voice (%d pages)" % len(recs)
    desc = "Stacked bar chart of %d pages by last-edit year: %s." % (
        len(recs), "; ".join("%d: %d" % (y, totals[y]) for y in ys if totals[y]))
    return "\n".join(svg_open(W, H, title, desc) + svg_header(title, sub, W) + parts + fn + ["</svg>"]) + "\n"


def typemix_svg(sec_title, recs):
    W = 960
    c = collections.Counter((r.get("type") or "unknown") for r in recs)
    rows = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))
    n = sum(c.values())
    lab_w = max(text_w(t, 13) for t, _ in rows) + 12
    L, Rm, T, rh = 24 + lab_w, 120, 96, 26
    pw = W - L - Rm
    vmax = rows[0][1]
    step = nice_step(vmax)
    top = int(math.ceil(vmax / float(step)) * step)
    B = T + rh * len(rows)
    parts = []
    for k in range(0, top + 1, step):
        x = L + pw * k / top
        parts.append('<line x1="%s" y1="%d" x2="%s" y2="%d" stroke="%s" stroke-width="%s"/>'
                     % (f1(x), T - 4, f1(x), B, RULE if k == 0 else "#eaecf0", "1" if k == 0 else "0.8"))
        parts.append('<text x="%s" y="%d" font-size="12" text-anchor="middle" fill="%s">%d</text>'
                     % (f1(x), B + 18, TEXT2, k))
    for i, (t, k) in enumerate(rows):
        y = T + i * rh
        w = pw * k / top
        parts.append('<text x="%s" y="%s" dy="0.35em" font-size="13" text-anchor="end">%s</text>'
                     % (f1(L - 10), f1(y + rh / 2.0 - 1), esc(t)))
        parts.append('<rect x="%s" y="%s" width="%s" height="%s" fill="%s"><title>%s: %d pages</title></rect>'
                     % (f1(L), f1(y + 4), f1(max(w, 1)), rh - 9, LINK, esc(t), k))
        pct = 100.0 * k / n
        parts.append('<text x="%s" y="%s" dy="0.35em" font-size="12.5">%d <tspan fill="%s">(%s%%)</tspan></text>'
                     % (f1(L + w + 8), f1(y + rh / 2.0 - 1), k, TEXT2, "&lt;1" if pct < 0.5 else "%d" % round(pct)))
    fn, y_end = footnote(["Page type as judged by the digest of each page (book, article, concept page, "
                          "project, video ...). Percentages of %d pages." % n], 24, B + 46, W - 48)
    H = int(y_end + 10)
    title = "%s — what kinds of pages?" % sec_title
    sub = "Pages by type (%d pages, %d types)" % (n, len(rows))
    desc = "Horizontal bar chart of page types: %s." % "; ".join("%s %d" % kv for kv in rows)
    return "\n".join(svg_open(W, H, title, desc) + svg_header(title, sub, W) + parts + fn + ["</svg>"]) + "\n"


# --------------------------------------------------------------------------- main

def build(a):
    sdir = a.section_dir
    if not os.path.isdir(sdir):
        raise MapError("section dir not found: %s" % sdir)
    recs = load_records(a.digests or os.path.join(sdir, "all_digests.jsonl"))
    title = a.title or section_title(sdir)
    counts, pairs = theme_graph(recs, a.include_other, a.max_themes)
    if not counts:
        raise MapError("no themes to draw")
    n_adhoc = sum(1 for r in recs if any(is_adhoc(t) for t in r["themes"])) if not a.include_other else 0

    purity = None
    pmap_path = a.primary_map or os.path.join(sdir, "clusters", "primary_map.json")
    if a.theme_groups:
        tg = load_json(a.theme_groups, "theme groups")
        assign = {t: str(tg.get(t) or "unassigned") for t in counts}
        labels = {g: cluster_label(g) for g in set(assign.values())}
        order = sorted(set(assign.values()), key=lambda g: (g == "unassigned", g))
        source, note = "theme-groups", "Groups as given in %s." % os.path.basename(a.theme_groups)
    elif a.grouping == "auto" and os.path.exists(pmap_path) and not a.no_clusters:
        pmap = load_json(pmap_path, "primary map")
        assign, purity, labels = groups_from_primary_map(recs, counts, pmap)
        order = sorted(set(assign.values()), key=lambda g: (g == "unassigned", g))
        source = "primary-map"
        note = ("Each page belongs to one cluster (clusters/primary_map.json); a theme is placed in the "
                "cluster that holds most of its pages (the share is in each node's tooltip when the SVG is opened on its own).")
    elif a.grouping == "auto":
        assign, labels = auto_groups(counts, pairs)
        order = sorted(set(assign.values()))
        source = "co-occurrence"
        note = ("No page clusters were supplied, so themes are grouped automatically into communities that "
                "co-occur more than chance (greedy modularity); group names are their two largest themes.")
    else:
        assign = {t: "all" for t in counts}
        labels, order, source = {"all": "all themes"}, ["all"], "none"
        note = "Themes ordered by size, clockwise from the top."

    out_dir = a.out or os.path.join(sdir, "figures")
    os.makedirs(out_dir, exist_ok=True)
    net, net_info = network_svg(title, len(recs), counts, pairs, assign, labels, order, a.top_edges,
                                note, n_adhoc, purity)
    figs = [("theme-network.svg", net, "Theme co-occurrence network"),
            ("theme-network-mobile.svg", network_mobile_svg(title, len(recs), counts, pairs, assign, labels, order,
                                                            purity), "Theme map, small-screen version"),
            ("recency.svg", recency_svg(title, recs), "Pages by year of last edit, stacked by voice"),
            ("type-mix.svg", typemix_svg(title, recs), "Pages by type")]
    written = []
    for name, svg, alt in figs:
        p = os.path.join(out_dir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(svg)
        written.append({"file": p, "alt": alt, "markdown": "![%s](figures/%s)" % (alt, name)})
    return {
        "section": title, "pages": len(recs), "figures": written,
        "grouping": source, "groups": {g: {"label": labels[g], "themes": sorted(t for t in counts if assign[t] == g)}
                                       for g in order},
        "themes": [{"theme": t, "pages": counts[t], "group": assign[t],
                    **({"share_in_group": purity.get(t)} if purity else {})}
                   for t in sorted(counts, key=lambda t: (-counts[t], t))],
        "pages_with_adhoc_themes": n_adhoc, **net_info,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Draw SVG theme map, recency and type-mix figures for a section.")
    ap.add_argument("--section-dir", required=True, help="section dir containing all_digests.jsonl")
    ap.add_argument("--digests", help="override path to all_digests.jsonl")
    ap.add_argument("--primary-map", help="override path to clusters/primary_map.json ({title: cluster})")
    ap.add_argument("--no-clusters", action="store_true", help="ignore the primary map")
    ap.add_argument("--theme-groups", help="JSON {theme: group} to group the network explicitly")
    ap.add_argument("--grouping", choices=("auto", "size"), default="auto",
                    help="auto: primary map if present, else co-occurrence communities; size: no grouping")
    ap.add_argument("--top-edges", type=int, default=40, help="number of strongest edges to draw (default 40)")
    ap.add_argument("--max-themes", type=int, default=40, help="draw at most this many (largest) themes")
    ap.add_argument("--include-other", action="store_true", help="fold ad-hoc 'other:*' themes into one node")
    ap.add_argument("--title", help="section title (default: meta.json / corpus title / dir name)")
    ap.add_argument("--out", help="output dir (default: <section-dir>/figures)")
    a = ap.parse_args(argv)
    if a.top_edges < 0 or a.max_themes < 1:
        sys.stderr.write("error: --top-edges must be >= 0 and --max-themes >= 1\n")
        return 1
    try:
        res = build(a)
    except (MapError, OSError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
