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
Unit tests for the p2pf-section-summary skill (fetch_section.py, prepare_batches.py).

All network access is mocked; no call reaches the live wiki.
"""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import MagicMock, patch

SKILLS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills")
SCRIPTS = os.path.join(SKILLS_DIR, "p2pf-section-summary", "scripts")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_script(script_name, args):
    """Run a skill script and return (returncode, stdout, stderr)."""
    result = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, script_name)] + args,
        capture_output=True, text=True, timeout=60,
    )
    return result.returncode, result.stdout, result.stderr


def _resp(payload, status=200):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload
    return r


class FakeWiki:
    """Stand-in for fetch_section.Wiki that answers from a routing function."""

    def __init__(self, router):
        self.router = router
        self.calls = 0
        self.log = []

    def get(self, **params):
        self.calls += 1
        self.log.append(params)
        return self.router(params)


# ---------------------------------------------------------------------------
# CLI tests (no network)
# ---------------------------------------------------------------------------

class TestSectionSummaryCLI(unittest.TestCase):

    def test_fetch_help(self):
        code, out, _ = run_script("fetch_section.py", ["--help"])
        self.assertEqual(code, 0)
        self.assertIn("Fetch a P2P Foundation Wiki category section", out)

    def test_fetch_missing_args(self):
        code, _, err = run_script("fetch_section.py", [])
        self.assertNotEqual(code, 0)
        self.assertIn("--category", err)

    def test_prepare_help(self):
        code, out, _ = run_script("prepare_batches.py", ["--help"])
        self.assertEqual(code, 0)
        self.assertIn("Prepare digest batches", out)

    def test_prepare_missing_args(self):
        code, _, _ = run_script("prepare_batches.py", [])
        self.assertNotEqual(code, 0)

    def test_prepare_missing_corpus_fails_cleanly(self):
        tmp = tempfile.mkdtemp()
        try:
            code, out, err = run_script("prepare_batches.py",
                                        ["--corpus", os.path.join(tmp, "nope"), "--out", os.path.join(tmp, "b")])
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertIn("error", json.loads(err))
        finally:
            shutil.rmtree(tmp)


# ---------------------------------------------------------------------------
# fetch_section.py
# ---------------------------------------------------------------------------

class TestWikiClient(unittest.TestCase):

    def setUp(self):
        self.mod = _load("fetch_section")

    def _wiki(self, responses):
        with patch.object(self.mod.cloudscraper, "create_scraper") as cs:
            session = MagicMock()
            session.get.side_effect = responses
            cs.return_value = session
            w = self.mod.Wiki(sleep=0)
        return w, session

    def test_default_params_and_no_custom_user_agent(self):
        w, session = self._wiki([_resp({"ok": 1})])
        with patch.object(self.mod.time, "sleep"):
            self.assertEqual(w.get(action="query"), {"ok": 1})
        _, kwargs = session.get.call_args
        self.assertEqual(kwargs["params"]["format"], "json")
        self.assertEqual(kwargs["params"]["formatversion"], "2")
        self.assertNotIn("headers", kwargs)  # Cloudflare 403s non-browser UAs
        self.assertEqual(w.calls, 1)

    def test_retries_then_succeeds(self):
        w, session = self._wiki([_resp({}, 503), Exception("boom"), _resp({"ok": 2})])
        with patch.object(self.mod.time, "sleep") as sl:
            self.assertEqual(w.get(action="query"), {"ok": 2})
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual(w.calls, 3)
        self.assertTrue(sl.called)

    def test_raises_after_four_failures(self):
        w, _ = self._wiki([_resp({}, 403)] * 4)
        with patch.object(self.mod.time, "sleep"):
            with self.assertRaises(RuntimeError) as cm:
                w.get(action="query")
        self.assertIn("HTTP 403", str(cm.exception))


class TestFetchFunctions(unittest.TestCase):

    def setUp(self):
        self.mod = _load("fetch_section")

    def test_category_members_paginates(self):
        pages = [
            {"query": {"categorymembers": [{"ns": 0, "title": "A"}, {"ns": 14, "title": "Category:Sub"}]},
             "continue": {"cmcontinue": "page|B", "continue": "-||"}},
            {"query": {"categorymembers": [{"ns": 0, "title": "B"}]}},
        ]
        w = FakeWiki(lambda p: pages.pop(0))
        out = self.mod.category_members(w, "Housing")
        self.assertEqual([m["title"] for m in out], ["A", "Category:Sub", "B"])
        self.assertEqual(w.log[0]["cmtitle"], "Category:Housing")
        self.assertEqual(w.log[1]["cmcontinue"], "page|B")

    def test_section_page_filters_links(self):
        payload = {"parse": {
            "title": "Category:Housing", "pageid": 13923, "wikitext": "=Intro=\n[[A]] [[B]]",
            "sections": [{"level": "1", "line": "Intro", "index": "1", "extra": "x"}],
            "links": [{"ns": 0, "title": "A", "exists": True},
                      {"ns": 0, "title": "Red link", "exists": False},
                      {"ns": 2, "title": "User:X", "exists": True},
                      {"ns": 0, "title": "B"}],
        }}
        w = FakeWiki(lambda p: payload)
        sec = self.mod.section_page(w, "Housing")
        self.assertEqual(sec["title"], "Category:Housing")
        self.assertEqual(sec["links"], ["A", "B"])
        self.assertEqual(sec["sections"], [{"level": "1", "line": "Intro", "index": "1"}])
        self.assertEqual(w.log[0]["page"], "Category:Housing")

    @staticmethod
    def _page(title, cats=("Housing",), text="text"):
        return {"title": title, "pageid": abs(hash(title)) % 10000, "touched": "2026-01-01T00:00:00Z",
                "length": len(text), "categories": [{"title": "Category:" + c} for c in cats],
                "revisions": [{"timestamp": "2025-05-05T00:00:00Z", "slots": {"main": {"content": text}}}]}

    def test_fetch_pages_batches_of_50_and_dedupes(self):
        titles = ["P%03d" % i for i in range(120)] + ["P000"]

        def router(p):
            return {"query": {"pages": [self._page(t) for t in p["titles"].split("|")]}}
        w = FakeWiki(router)
        with redirect_stderr(io.StringIO()):
            pages = self.mod.fetch_pages(w, titles)
        self.assertEqual(len(pages), 120)
        self.assertEqual([len(c["titles"].split("|")) for c in w.log], [50, 50, 20])
        p = pages["P007"]
        self.assertEqual(p["wikitext"], "text")
        self.assertEqual(p["last_rev"], "2025-05-05T00:00:00Z")
        self.assertEqual(p["categories"], ["Housing"])

    def test_fetch_pages_missing_and_redirects(self):
        def router(p):
            return {"query": {
                "redirects": [{"from": "Old Name", "to": "New Name"}],
                "pages": [self._page("New Name"), {"title": "Ghost", "missing": True}]}}
        w = FakeWiki(router)
        with redirect_stderr(io.StringIO()):
            pages = self.mod.fetch_pages(w, ["Old Name", "Ghost"])
        self.assertTrue(pages["Ghost"]["missing"])
        self.assertEqual(pages["New Name"]["redirected_from"], ["Old Name"])

    def test_fetch_pages_follows_category_continuation(self):
        first = {"continue": {"clcontinue": "1|Zed", "continue": "||revisions|info"},
                 "query": {"pages": [self._page("A", cats=("Housing",))]}}
        second = {"query": {"pages": [{"title": "A", "categories": [{"title": "Category:Zed"},
                                                                     {"title": "Category:Housing"}]}]}}
        seq = [first, second]
        w = FakeWiki(lambda p: seq.pop(0))
        with redirect_stderr(io.StringIO()):
            pages = self.mod.fetch_pages(w, ["A"])
        self.assertEqual(pages["A"]["categories"], ["Housing", "Zed"])
        self.assertEqual(w.log[1]["clcontinue"], "1|Zed")
        self.assertEqual(w.log[1]["titles"], "A")


class TestFetchMain(unittest.TestCase):

    def setUp(self):
        self.mod = _load("fetch_section")
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _router(self, p):
        if p.get("action") == "parse":
            return {"parse": {"title": "Category:Housing", "pageid": 1, "wikitext": "=Intro=\n[[Member A]] [[Linked B]]",
                              "sections": [{"level": "1", "line": "Intro", "index": "1"}],
                              "links": [{"ns": 0, "title": "Member A", "exists": True},
                                        {"ns": 0, "title": "Linked B", "exists": True}]}}
        if p.get("list") == "categorymembers":
            return {"query": {"categorymembers": [{"ns": 0, "title": "Member A"}, {"ns": 0, "title": "Member C"},
                                                  {"ns": 14, "title": "Category:Sub"}]}}
        out = []
        for t in p["titles"].split("|"):
            cats = [] if t == "Linked B" else [{"title": "Category:Housing"}]
            out.append({"title": t, "pageid": len(t), "touched": None, "length": 3, "categories": cats,
                        "revisions": [{"timestamp": "2020-01-01T00:00:00Z", "slots": {"main": {"content": "x"}}}]})
        return {"query": {"pages": out}}

    def _run(self, extra):
        fake = FakeWiki(self._router)
        argv = ["fetch_section.py", "--category", "Housing", "--out", self.tmp] + extra
        buf = io.StringIO()
        with patch.object(self.mod, "Wiki", return_value=fake), patch.object(sys, "argv", argv), \
                redirect_stdout(buf), redirect_stderr(io.StringIO()):
            self.mod.main()
        return json.loads(buf.getvalue()), fake

    def test_main_writes_corpus(self):
        manifest, fake = self._run([])
        self.assertEqual(manifest["category"], "Housing")
        self.assertEqual(manifest["category_members"], 2)
        self.assertEqual(manifest["linked_non_members_requested"], 0)
        self.assertEqual(manifest["pages_written"], 2)
        self.assertEqual(manifest["api_calls"], fake.calls)
        for f in ("section.json", "members.jsonl", "manifest.json"):
            self.assertTrue(os.path.exists(os.path.join(self.tmp, f)), f)
        rows = {r["title"]: r for r in map(json.loads, open(os.path.join(self.tmp, "members.jsonl")))}
        self.assertTrue(rows["Member A"]["in_category"])
        self.assertTrue(rows["Member A"]["linked_from_section"])
        self.assertFalse(rows["Member C"]["linked_from_section"])

    def test_main_include_linked(self):
        manifest, _ = self._run(["--include-linked"])
        self.assertEqual(manifest["linked_non_members_requested"], 1)
        rows = {r["title"]: r for r in map(json.loads, open(os.path.join(self.tmp, "members.jsonl")))}
        self.assertFalse(rows["Linked B"]["in_category"])
        self.assertTrue(rows["Linked B"]["linked_from_section"])


# ---------------------------------------------------------------------------
# prepare_batches.py
# ---------------------------------------------------------------------------

class TestPrepareHelpers(unittest.TestCase):

    def setUp(self):
        self.mod = _load("prepare_batches")

    def test_page_url(self):
        self.assertEqual(self.mod.page_url("Michel Bauwens"), "https://wiki.p2pfoundation.net/Michel_Bauwens")

    def test_to_text(self):
        wt = ("{{Infobox|x=1}}\n=Description=\n'''Bold''' and [[Peer Production|peer]] and [[Commons]].\n"
              "See [https://example.org the site].<ref>cite</ref><ref name=a/>\n"
              "==More==\n<b>tag</b>\n\n\n\ntail\n[[Category:Housing]]")
        txt = self.mod.to_text(wt)
        self.assertIn("## Description", txt)
        self.assertIn("### More", txt)
        self.assertIn("Bold and peer and Commons.", txt)
        self.assertIn("the site <https://example.org>", txt)
        for gone in ("{{", "Infobox", "<ref", "cite", "Category:", "'''", "<b>", "\n\n\n"):
            self.assertNotIn(gone, txt)

    def test_guess_type(self):
        g = self.mod.guess_type
        self.assertEqual(g({"title": "X", "categories": ["Books"]}, ""), "book")
        self.assertEqual(g({"title": "X", "categories": ["Podcasts"]}, ""), "podcast")
        self.assertEqual(g({"title": "X", "categories": ["Bios"]}, ""), "person")
        self.assertEqual(g({"title": "X", "categories": []}, "A new book, ISBN 123"), "book")
        self.assertEqual(g({"title": "Open Housing Network", "categories": []}, "..."), "project/initiative")
        self.assertEqual(g({"title": "Thing", "categories": []}, "An essay by Jane Doe"), "article")
        self.assertEqual(g({"title": "Thing", "categories": []}, "plain words"), "concept/other")


class TestPrepareMain(unittest.TestCase):

    def setUp(self):
        self.mod = _load("prepare_batches")
        self.tmp = tempfile.mkdtemp()
        self.corpus = os.path.join(self.tmp, "corpus")
        self.out = os.path.join(self.tmp, "batches")
        os.makedirs(self.corpus)
        pages = [
            {"title": "beta page", "pageid": 2, "last_rev": "2021-01-01T00:00:00Z", "categories": ["Housing"],
             "in_category": True, "linked_from_section": False,
             "wikitext": "Text by Michel Bauwens in 2019 and 2021. [https://a.example/x src]"},
            {"title": "Alpha", "pageid": 1, "categories": ["Books", "Housing"], "in_category": True,
             "linked_from_section": True, "wikitext": "=Intro=\n" + "word " * 400},
            {"title": "Gamma", "pageid": 3, "categories": [], "wikitext": "short, 1800 not a year"},
        ]
        with open(os.path.join(self.corpus, "members.jsonl"), "w") as f:
            for p in pages:
                f.write(json.dumps(p) + "\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _run(self, *extra):
        argv = ["prepare_batches.py", "--corpus", self.corpus, "--out", self.out] + list(extra)
        buf = io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(buf):
            self.mod.main()
        return json.loads(buf.getvalue())

    def test_index_and_single_batch(self):
        res = self._run()
        self.assertEqual(res["pages"], 3)
        self.assertEqual(len(res["batches"]), 1)
        idx = [json.loads(l) for l in open(os.path.join(self.out, "index.jsonl"))]
        self.assertEqual([m["title"] for m in idx], ["Alpha", "beta page", "Gamma"])  # case-insensitive sort
        alpha, beta, gamma = idx
        self.assertEqual(alpha["type_guess"], "book")
        self.assertEqual(beta["url"], "https://wiki.p2pfoundation.net/beta_page")
        self.assertEqual((beta["years_min"], beta["years_max"]), (2019, 2021))
        self.assertEqual(beta["n_urls"], 1)
        self.assertEqual(beta["first_url"], "https://a.example/x")
        self.assertTrue(beta["mentions_bauwens_or_p2pf"])
        self.assertFalse(gamma["mentions_bauwens_or_p2pf"])
        self.assertIsNone(gamma["years_min"])
        batch = open(os.path.join(self.out, "batch_01.md")).read()
        self.assertIn("=================== PAGE: Alpha", batch)
        self.assertIn("URL: https://wiki.p2pfoundation.net/Alpha", batch)
        self.assertIn("## Intro", batch)
        self.assertNotIn("TRUNCATED", batch)

    def test_truncation(self):
        self._run("--max-chars", "400")
        batch = open(os.path.join(self.out, "batch_01.md")).read()
        self.assertIn("[... TRUNCATED", batch)
        idx = [json.loads(l) for l in open(os.path.join(self.out, "index.jsonl"))]
        self.assertGreater(idx[0]["chars"], 400)  # full length is recorded, not truncated length

    def test_batch_splitting(self):
        res = self._run("--batch-chars", "300")
        self.assertEqual(len(res["batches"]), 3)
        self.assertEqual(sum(b["pages"] for b in res["batches"]), 3)
        for i in (1, 2, 3):
            self.assertTrue(os.path.exists(os.path.join(self.out, "batch_%02d.md" % i)))


if __name__ == "__main__":
    unittest.main()
