import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import _path  # noqa: F401
from ai_news import fetch, sources, state
from ai_news.http import FetchError
from test_sources import gh_release, read


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "root")
        self.data = os.path.join(self.tmp, "data")
        self.env = mock.patch.dict(os.environ, {"AI_NEWS_TMP_ROOT": self.root})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def probe(self, ids_by_source, extra=()):
        def prober(name):
            v = ids_by_source[name]
            if isinstance(v, Exception):
                raise v
            return v
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = fetch.main(["--probe", "--data-dir", self.data, *extra], prober=prober)
        lines = out.getvalue().strip().splitlines()
        return code, lines, json.loads(lines[-1])

    def test_probe_counts_without_writing(self):
        for s in ("claude-code", "codex", "anthropic-news", "openai-news"):
            state.save_seen(self.data, s, ["a", "b"])
        before = {s: state.load_seen(self.data, s) for s in ("claude-code", "codex")}
        code, lines, js = self.probe({"claude-code": ["n1", "n2", "a", "b"], "codex": ["a", "b"],
                                      "anthropic-news": ["a"], "openai-news": ["b"]})
        self.assertEqual(code, 0)
        self.assertEqual(js, {"new": {"claude-code": 2, "codex": 0, "anthropic-news": 0, "openai-news": 0},
                              "total": 2, "failed": [], "no_record": []})
        self.assertIn("claude-code: 새 글 2개", lines)
        self.assertIn("합계: 새 글 2개", lines)
        self.assertEqual({s: state.load_seen(self.data, s) for s in ("claude-code", "codex")}, before)
        self.assertFalse(os.path.exists(self.root))

    def test_probe_no_record_listed(self):
        state.save_seen(self.data, "codex", ["a"])
        code, lines, js = self.probe({"claude-code": ["x", "y"], "codex": ["a"]}, ["sources=claude-code,codex"])
        self.assertEqual(code, 0)
        self.assertEqual(js["no_record"], ["claude-code"])
        self.assertEqual(js["new"], {"claude-code": 0, "codex": 0})
        self.assertTrue(any("claude-code" in ln and "기록 없음" in ln for ln in lines))
        self.assertIsNone(state.load_seen(self.data, "claude-code"))

    def test_probe_failed_source(self):
        state.save_seen(self.data, "codex", ["a"])
        code, lines, js = self.probe({"claude-code": FetchError("연결 실패"), "codex": ["a", "z"]},
                                     ["sources=claude-code,codex"])
        self.assertEqual(code, 0)
        self.assertEqual(js["failed"], ["claude-code"])
        self.assertEqual(js["new"], {"codex": 1})
        self.assertEqual(js["total"], 1)

    def test_probe_needs_data_dir(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(fetch.main(["--probe"], prober=lambda n: []), 2)


class ProbeIdsTest(unittest.TestCase):
    def test_github_one_small_page(self):
        calls = []

        def get(url):
            calls.append(url)
            return json.dumps([gh_release("v2", pre=True), gh_release("v1")]).encode()

        self.assertEqual(sources.probe_ids("codex", get), ["v1"])
        self.assertEqual(len(calls), 1)
        self.assertIn("per_page=10", calls[0])
        self.assertIn("page=1", calls[0])

    def test_anthropic_list_only(self):
        calls = []

        def get(url):
            calls.append(url)
            return read("anthropic-news.html", "rb")

        ids = sources.probe_ids("anthropic-news", get)
        self.assertTrue(ids)
        self.assertEqual(calls, ["https://www.anthropic.com/news"])

    def test_openai_rss(self):
        self.assertEqual(len(sources.probe_ids("openai-news", lambda u: read("openai-rss.xml", "rb"))), 20)


if __name__ == "__main__":
    unittest.main()
