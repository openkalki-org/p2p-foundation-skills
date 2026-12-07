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

"""
Unit tests for p2pf-section-summary post-digest tools:
aggregate_digests.py, check_wiki_links.py, theme_map.py.

All network access is mocked; no call reaches the live wiki.
"""

import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import MagicMock, patch

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "skills", "p2pf-section-summary", "scripts")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_script(name, args):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, name)] + args,
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr


def call_main(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = mod.main(argv)
    return rc, out.getvalue(), err.getvalue()


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")


def digest(title, themes, **kw):
    d = {"title": title, "type": "article", "authors": [], "year": None, "summary": "s", "key_claims": [],
         "voice": "other", "p2pf_commentary": None, "themes": themes, "stance": "descriptive",
         "geography": None, "substance": 2, "truncated": False, "notes": None}
    d.update(kw)
    return d


# ---------------------------------------------------------------------------
# aggregate_digests.py
# ---------------------------------------------------------------------------

class TestAggregateDigests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.ag = _load("aggregate_digests")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        write_jsonl(os.path.join(self.tmp, "batches", "index.jsonl"), [
            {"title": "Alpha", "url": "https://wiki.p2pfoundation.net/Alpha", "pageid": 1,
             "last_rev": "2023-05-01T00:00:00Z", "in_category": True, "linked_from_section": True, "chars": 100},
            {"title": "Beta (thing)", "pageid": 2, "last_rev": "2017-01-01T00:00:00Z",
             "in_category": True, "linked_from_section": False, "chars": 50},
            {"title": "Gamma", "pageid": 3, "last_rev": "2024-01-01T00:00:00Z", "in_category": True,
             "linked_from_section": False, "chars": 10},
        ])
        write_jsonl(os.path.join(self.tmp, "digests", "batch_01.jsonl"), [
            digest("Alpha", ["Planning (incl. calculation)", "commons", "planning"], year=2019, substance=3,
                   voice="p2pf", p2pf_commentary="Michel says"),
            digest("Beta (thing)", ["commons"], year="2008"),
            "",
        ])
        write_jsonl(os.path.join(self.tmp, "digests", "batch_02.jsonl"), [
            digest("Alpha", ["dup"]),
        ])

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_norm_theme_and_dedupe(self):
        self.assertEqual(self.ag.norm_theme(" Market Mechanisms (prices) "), "market mechanisms")
        self.assertEqual(self.ag.norm_theme(""), "unthemed")
        self.assertEqual(self.ag.norm_themes(["A", "a (x)", "b"]), ["a", "b"])
        self.assertEqual(self.ag.norm_themes([]), ["unthemed"])

    def test_as_int(self):
        self.assertEqual(self.ag.as_int("2019"), 2019)
        self.assertEqual(self.ag.as_int(3), 3)
        self.assertIsNone(self.ag.as_int("c. 2019"))
        self.assertIsNone(self.ag.as_int(True))

    def test_aggregate_outputs(self):
        rc, out, err = call_main(self.ag, ["--section-dir", self.tmp])
        self.assertEqual(rc, 0, err)
        stats = json.loads(out)
        self.assertEqual(stats["pages"], 2)
        self.assertEqual(stats["duplicates"], ["Alpha"])
        self.assertEqual(stats["missing_digests"], ["Gamma"])
        self.assertIn("duplicate", err)
        self.assertEqual(dict(stats["by_theme"]), {"planning": 1, "commons": 2})  # deduped per page
        self.assertEqual(stats["theme_pairs"], [[["commons", "planning"], 1]])
        self.assertEqual(dict(stats["by_source_decade"]), {"2000s": 1, "2010s": 1})
        self.assertEqual(dict(stats["by_last_edit_year"]), {"2017": 1, "2023": 1})
        self.assertEqual(stats["with_p2pf_commentary"], 1)
        self.assertEqual(stats["linked_from_section_page"], 1)
        with open(os.path.join(self.tmp, "stats.json")) as f:
            self.assertEqual(json.load(f), stats)
        recs = [json.loads(l) for l in open(os.path.join(self.tmp, "all_digests.jsonl"))]
        self.assertEqual([r["title"] for r in recs], ["Alpha", "Beta (thing)"])
        self.assertEqual(recs[0]["last_rev"], "2023-05-01T00:00:00Z")
        # url falls back to a wiki URL built from the title when the index has none
        self.assertEqual(recs[1]["url"], "https://wiki.p2pfoundation.net/Beta_(thing)")
        dossier = open(os.path.join(self.tmp, "themes", "commons.md")).read()
        self.assertTrue(dossier.startswith("# Theme dossier: commons (2 pages)"))
        self.assertLess(dossier.index("Alpha"), dossier.index("Beta"))  # substance 3 first
        self.assertIn("P2PF commentary: Michel says", dossier)

    def test_digest_values_not_blanked_without_index(self):
        os.remove(os.path.join(self.tmp, "batches", "index.jsonl"))
        os.remove(os.path.join(self.tmp, "digests", "batch_02.jsonl"))
        write_jsonl(os.path.join(self.tmp, "digests", "batch_01.jsonl"),
                    [digest("Solo", ["x"], last_rev="2020-01-01T00:00:00Z")])
        rc, out, err = call_main(self.ag, ["--section-dir", self.tmp])
        self.assertEqual(rc, 0, err)
        self.assertIn("index.jsonl not found", err)
        self.assertEqual(dict(json.loads(out)["by_last_edit_year"]), {"2020": 1})

    def test_malformed_line_fails_with_location(self):
        write_jsonl(os.path.join(self.tmp, "digests", "batch_03.jsonl"), ['{"title": "X",'])
        rc, out, err = call_main(self.ag, ["--section-dir", self.tmp])
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")
        self.assertIn("batch_03.jsonl:1", err)

    def test_no_digests_fails(self):
        shutil.rmtree(os.path.join(self.tmp, "digests"))
        rc, _, err = call_main(self.ag, ["--section-dir", self.tmp])
        self.assertEqual(rc, 1)
        self.assertIn("no digests", err)

    def test_cli_missing_dir(self):
        rc, out, err = run_script("aggregate_digests.py", ["--section-dir", "/nonexistent/dir"])
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")
        self.assertIn("error:", err)

    def test_cli_help(self):
        rc, out, _ = run_script("aggregate_digests.py", ["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--section-dir", out)


# ---------------------------------------------------------------------------
# check_wiki_links.py
# ---------------------------------------------------------------------------

MD = """# Test
[A](https://wiki.p2pfoundation.net/Peer_Production#History) and [[Commons|the commons]].
[paren](https://wiki.p2pfoundation.net/Foo_(bar)) [[Nope Page]] [[Peer Production#Nowhere]]
[[:Category:Housing]] [old](https://wiki.p2pfoundation.net/index.php?title=Commons&oldid=5)
[img](https://wiki.p2pfoundation.net/images/x.png) [ext](https://example.org/Commons)
```
[[Inside Fence]]
```
[[Redirected Page]]
"""


def fake_api(params):
    if params["action"] == "query":
        titles = params["titles"].split("|")
        pages = []
        q = {"redirects": [], "pages": pages}
        for t in titles:
            if t == "Redirected Page":
                q["redirects"].append({"from": t, "to": "Commons"})
                t = "Commons"
            pages.append({"title": t, "missing": True} if t == "Nope Page" else {"title": t, "pageid": 1})
        return {"query": q}
    if params["action"] == "parse":
        return {"parse": {"sections": [{"line": "History", "anchor": "History"},
                                       {"line": "See <i>also</i>", "anchor": "See_also"}]}}
    raise AssertionError(params)


class TestCheckWikiLinks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cl = _load("check_wiki_links")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.md = os.path.join(self.tmp, "a.md")
        with open(self.md, "w", encoding="utf-8") as f:
            f.write(MD)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_extract(self):
        links = self.cl.extract([self.md])
        got = sorted((t, f) for _, _, t, f in links)
        self.assertEqual(got, sorted([
            ("Peer Production", "History"), ("Commons", None), ("Foo (bar)", None), ("Nope Page", None),
            ("Peer Production", "Nowhere"), ("Category:Housing", None), ("Commons", None),
            ("Redirected Page", None)]))
        self.assertNotIn("Inside Fence", [t for _, _, t, _ in links])
        lines = {t: ln for _, ln, t, _ in links}
        self.assertEqual(lines["Redirected Page"], 9)

    def test_anchor_of(self):
        self.assertEqual(self.cl.anchor_of("See <i>also</i> [[X|the x]]"), "See_also_the_x")

    def test_check_with_mocked_wiki(self):
        wiki = MagicMock()
        wiki.get.side_effect = lambda **p: fake_api(p)
        res = self.cl.check(self.cl.extract([self.md]), wiki)
        self.assertEqual(res["missing_pages"], ["Nope Page"])
        self.assertEqual(res["missing_links"], [{"file": self.md, "line": 3, "title": "Nope Page"}])
        self.assertEqual(res["bad_anchors"], [{"file": self.md, "line": 3, "page": "Peer Production",
                                               "anchor": "Nowhere"}])
        self.assertEqual(res["redirects"], {"Redirected Page": "Commons"})
        actions = [c.kwargs["action"] for c in wiki.get.call_args_list]
        self.assertEqual(actions, ["query", "parse"])

    def test_batches_of_50(self):
        wiki = MagicMock()
        wiki.get.side_effect = lambda **p: fake_api(p)
        links = [("f", 1, "Page %03d" % i, None) for i in range(120)]
        res = self.cl.check(links, wiki)
        self.assertEqual(res["checked"], 120)
        sizes = [len(c.kwargs["titles"].split("|")) for c in wiki.get.call_args_list]
        self.assertEqual(sizes, [50, 50, 20])

    def test_wiki_client_retries_and_uses_default_ua(self):
        sess = MagicMock()
        bad = MagicMock(status_code=503)
        good = MagicMock(status_code=200)
        good.json.return_value = {"ok": 1}
        sess.get.side_effect = [bad, good]
        with patch.object(self.cl.cloudscraper, "create_scraper", return_value=sess), \
                patch.object(self.cl.time, "sleep"):
            w = self.cl.Wiki(sleep=0)
            self.assertEqual(w.get(action="query"), {"ok": 1})
        self.assertEqual(w.calls, 2)
        self.assertNotIn("headers", sess.get.call_args.kwargs)
        self.assertEqual(sess.get.call_args.kwargs["params"]["format"], "json")

    def test_wiki_client_gives_up(self):
        sess = MagicMock()
        sess.get.side_effect = ConnectionError("boom")
        with patch.object(self.cl.cloudscraper, "create_scraper", return_value=sess), \
                patch.object(self.cl.time, "sleep"):
            with self.assertRaises(self.cl.CheckError):
                self.cl.Wiki(sleep=0).get(action="query")
        self.assertEqual(sess.get.call_count, 4)

    def _main_with_fake(self, argv):
        fake = MagicMock()
        fake.calls = 2
        fake.get.side_effect = lambda **p: fake_api(p)
        with patch.object(self.cl, "Wiki", return_value=fake):
            return call_main(self.cl, argv)

    def test_main_report_only_and_strict(self):
        rc, out, err = self._main_with_fake([self.md])
        self.assertEqual(rc, 0)
        res = json.loads(out)
        self.assertEqual(res["files"], 1)
        self.assertEqual(res["api_calls"], 2)
        self.assertIn("1 missing page", err)
        rc, out, _ = self._main_with_fake([self.md, "--strict"])
        self.assertEqual(rc, 1)
        self.assertTrue(json.loads(out)["missing_pages"])

    def test_main_unreadable_file(self):
        rc, out, err = self._main_with_fake([os.path.join(self.tmp, "missing.md")])
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")
        self.assertIn("cannot read", err)

    def test_cli_help(self):
        rc, out, _ = run_script("check_wiki_links.py", ["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--strict", out)


# ---------------------------------------------------------------------------
# theme_map.py
# ---------------------------------------------------------------------------

def sample_records():
    rows = []
    spec = [  # (title, themes, type, year, voice)
        ("P1", ["planning", "cybernetics"], "book", "2023", "p2pf"),
        ("P2", ["planning", "cybernetics"], "article", "2023", "other"),
        ("P3", ["planning", "markets"], "article", "2019", "mixed"),
        ("P4", ["commons", "crypto"], "concept", "2024", "other"),
        ("P5", ["commons", "crypto", "other:foo"], "concept", "2024", "other"),
        ("P6", ["commons", "planning"], "project/initiative", "2016", "other"),
        ("P7", ["markets", "cybernetics"], "article", None, "p2pf"),
        ("P8", ["other:bar"], "quote", "2016", "other"),
    ]
    for t, th, ty, yr, v in spec:
        rows.append({"title": t, "url": "https://wiki.p2pfoundation.net/" + t, "themes": th, "type": ty,
                     "year": None, "voice": v, "substance": 2,
                     "last_rev": (yr + "-03-01T00:00:00Z") if yr else None})
    return rows


class TestThemeMap(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tm = _load("theme_map")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        write_jsonl(os.path.join(self.tmp, "all_digests.jsonl"), sample_records())
        with open(os.path.join(self.tmp, "meta.json"), "w") as f:
            json.dump({"title": "Test Section"}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _write_map(self):
        os.makedirs(os.path.join(self.tmp, "clusters"))
        pm = {"P1": "B-planning", "P2": "B-planning", "P3": "C-markets", "P4": "D-commons",
              "P5": "D-commons", "P6": "D-commons", "P7": "C-markets"}
        with open(os.path.join(self.tmp, "clusters", "primary_map.json"), "w") as f:
            json.dump(pm, f)

    def _svgs(self):
        out = {}
        for n in ("theme-network.svg", "theme-network-mobile.svg", "recency.svg", "type-mix.svg"):
            p = os.path.join(self.tmp, "figures", n)
            with open(p, encoding="utf-8") as f:
                txt = f.read()
            root = ET.fromstring(txt)  # well-formed XML
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertTrue(root.get("viewBox"))
            self.assertNotIn("<script", txt)
            self.assertIsNone(re.search(r'(href|src)="(https?:)?//', txt))  # self-contained
            out[n] = txt
        return out

    def test_graph_excludes_adhoc(self):
        recs = self.tm.load_records(os.path.join(self.tmp, "all_digests.jsonl"))
        counts, pairs = self.tm.theme_graph(recs, include_other=False, max_themes=40)
        self.assertEqual(counts, {"planning": 4, "cybernetics": 3, "markets": 2, "commons": 3, "crypto": 2})
        self.assertEqual(pairs[("cybernetics", "planning")], 2)
        self.assertEqual(pairs[("commons", "crypto")], 2)
        counts, _ = self.tm.theme_graph(recs, include_other=True, max_themes=40)
        self.assertEqual(counts[self.tm.OTHER_NODE], 2)
        counts, _ = self.tm.theme_graph(recs, include_other=False, max_themes=2)
        self.assertEqual(set(counts), {"planning", "commons"})  # ties broken by name

    def test_primary_map_plurality(self):
        recs = self.tm.load_records(os.path.join(self.tmp, "all_digests.jsonl"))
        counts, _ = self.tm.theme_graph(recs, False, 40)
        pm = {"P1": "B-planning", "P2": "B-planning", "P3": "C-markets", "P6": ["D-commons"]}
        assign, purity, labels = self.tm.groups_from_primary_map(recs, counts, pm)
        self.assertEqual(assign["planning"], "B-planning")
        self.assertEqual(purity["planning"], 0.5)
        self.assertEqual(assign["crypto"], "unassigned")
        self.assertEqual(labels["B-planning"], "B · planning")

    def test_greedy_modularity_two_communities(self):
        pairs = {("a", "b"): 10, ("b", "c"): 8, ("a", "c"): 9, ("d", "e"): 10, ("e", "f"): 7,
                 ("d", "f"): 9, ("c", "d"): 1}
        comms = self.tm.greedy_modularity(list("abcdef"), pairs)
        self.assertEqual(sorted(sorted(c) for c in comms), [["a", "b", "c"], ["d", "e", "f"]])

    def test_main_with_primary_map(self):
        self._write_map()
        rc, out, err = call_main(self.tm, ["--section-dir", self.tmp, "--top-edges", "3"])
        self.assertEqual(rc, 0, err)
        res = json.loads(out)
        self.assertEqual(res["grouping"], "primary-map")
        self.assertEqual(res["section"], "Test Section")
        self.assertEqual(res["edges_shown"], 3)
        self.assertEqual(res["pages_with_adhoc_themes"], 2)
        self.assertEqual([f["markdown"] for f in res["figures"]],
                         ["![Theme co-occurrence network](figures/theme-network.svg)",
                          "![Theme map, small-screen version](figures/theme-network-mobile.svg)",
                          "![Pages by year of last edit, stacked by voice](figures/recency.svg)",
                          "![Pages by type](figures/type-mix.svg)"])
        svgs = self._svgs()
        net = svgs["theme-network.svg"]
        self.assertEqual(net.count("<path "), 3)
        self.assertEqual(net.count("<circle ") - net.count('stroke-dasharray'), 5 + 3)  # nodes + legend dots
        self.assertIn("B · planning", net)
        self.assertIn("2 pages also carry ad-hoc", net)
        rec = svgs["recency.svg"]
        for y in ("2016", "2019", "2023", "2024"):
            self.assertIn(">%s<" % y, rec)
        self.assertIn("without a revision date", " ".join(re.findall(r">([^<]*)</text>", rec)))
        self.assertIn("1 page without", " ".join(re.findall(r">([^<]*)</text>", rec)))
        self.assertIn(">quote<", svgs["type-mix.svg"])
        mob = svgs["theme-network-mobile.svg"]
        self.assertIn('width="420"', mob)
        self.assertIn("B · planning", mob)
        self.assertIn("Strongest co-occurrences", mob)
        self.assertEqual(mob.count("<rect ") - 1, 5)  # one bar per theme (+ background)

    def test_text_w_and_wrap_fit_canvas(self):
        # DejaVu Sans metrics: "m" is wide, "i" narrow; wrapped footnotes never exceed their width
        self.assertGreater(self.tm.text_w("mmmm", 10), self.tm.text_w("iiii", 10) * 3)
        self.assertAlmostEqual(self.tm.text_w("a", 1000), 613)
        long = ("Lines join themes tagged on the same page; width is proportional to the number of shared pages. " * 4)
        for ln in self.tm.wrap(long, 912, 11.5):
            self.assertLessEqual(self.tm.text_w(ln, 11.5), 912)

    def test_deterministic(self):
        self._write_map()
        call_main(self.tm, ["--section-dir", self.tmp])
        first = self._svgs()
        call_main(self.tm, ["--section-dir", self.tmp])
        self.assertEqual(first, self._svgs())

    def test_auto_grouping_and_size(self):
        rc, out, _ = call_main(self.tm, ["--section-dir", self.tmp])
        self.assertEqual(rc, 0)
        res = json.loads(out)
        self.assertEqual(res["grouping"], "co-occurrence")
        grouped = sorted(sorted(g["themes"]) for g in res["groups"].values())
        self.assertIn(["commons", "crypto"], grouped)
        rc, out, _ = call_main(self.tm, ["--section-dir", self.tmp, "--grouping", "size"])
        self.assertEqual(json.loads(out)["grouping"], "none")

    def test_theme_groups_file(self):
        tg = os.path.join(self.tmp, "groups.json")
        with open(tg, "w") as f:
            json.dump({"planning": "Plan", "cybernetics": "Plan", "commons": "Commons"}, f)
        rc, out, _ = call_main(self.tm, ["--section-dir", self.tmp, "--theme-groups", tg, "--out",
                                         os.path.join(self.tmp, "elsewhere")])
        self.assertEqual(rc, 0)
        res = json.loads(out)
        self.assertEqual(res["grouping"], "theme-groups")
        self.assertEqual(sorted(res["groups"]), ["Commons", "Plan", "unassigned"])
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "elsewhere", "type-mix.svg")))

    def test_escapes_xml(self):
        write_jsonl(os.path.join(self.tmp, "all_digests.jsonl"),
                    [{"title": "X", "themes": ["a<b & c"], "type": "<odd>", "voice": "other",
                      "last_rev": "2020-01-01"}])
        rc, _, err = call_main(self.tm, ["--section-dir", self.tmp, "--title", 'Q&A "sec"'])
        self.assertEqual(rc, 0, err)
        self._svgs()

    def test_errors(self):
        rc, out, err = call_main(self.tm, ["--section-dir", os.path.join(self.tmp, "nope")])
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("section dir not found", err)
        os.remove(os.path.join(self.tmp, "all_digests.jsonl"))
        rc, _, err = call_main(self.tm, ["--section-dir", self.tmp])
        self.assertEqual(rc, 1)
        self.assertIn("aggregate_digests.py", err)
        write_jsonl(os.path.join(self.tmp, "all_digests.jsonl"), ["{bad"])
        rc, _, err = call_main(self.tm, ["--section-dir", self.tmp])
        self.assertEqual(rc, 1)
        self.assertIn("all_digests.jsonl:1", err)

    def test_cli_help(self):
        rc, out, _ = run_script("theme_map.py", ["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--top-edges", out)


if __name__ == "__main__":
    unittest.main()
