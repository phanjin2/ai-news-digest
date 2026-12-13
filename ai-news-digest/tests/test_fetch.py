import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import _path  # noqa: F401
from ai_news import fetch


def fake_fetcher(failing=()):
    def f(name, limit, get=None):
        if name in failing:
            return {"ok": False, "error": "가져오기 실패: 연결 실패", "items": [], "all_ids": []}
        items = [{"source": name, "id": f"{name}-{i}", "title": f"t{i}", "link": f"https://x/{name}/{i}",
                  "date": "2026-12-01", "body": "- Added a", "body_kind": "release_notes",
                  "counts": {"new": 1, "changed": 0, "fixed": 0, "deprecating": 0, "other": 0}}
                 for i in range(limit)]
        return {"ok": True, "error": None, "items": items, "all_ids": [i["id"] for i in items]}
    return f


class FetchMainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "root")
        self.env = mock.patch.dict(os.environ, {"AI_NEWS_TMP_ROOT": self.root})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def run_main(self, argv, fetcher=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = fetch.main(argv, fetcher=fetcher or fake_fetcher())
        return code, out.getvalue(), err.getvalue()

    def test_writes_three_files(self):
        code, out, _ = self.run_main(["--session", "s1", "--data-dir", self.tmp, "sources=claude-code", "limit=2"])
        self.assertEqual(code, 0)
        d = os.path.join(self.root, "s1")
        for name in ("fetched.json", "fetched_view.md", "pending.json"):
            self.assertTrue(os.path.exists(os.path.join(d, name)), name)
        with open(os.path.join(d, "fetched.json"), encoding="utf-8") as f:
            fetched = json.load(f)
        self.assertEqual(fetched["options"]["limit"], 2)
        self.assertEqual(list(fetched["sources"]), ["claude-code"])
        self.assertEqual(len(fetched["sources"]["claude-code"]["items"]), 2)
        with open(os.path.join(d, "pending.json"), encoding="utf-8") as f:
            pending = json.load(f)
        self.assertEqual(pending["session"], "s1")
        self.assertEqual(pending["data_dir"], os.path.abspath(self.tmp))
        self.assertIn("fetched_view.md", out)
        self.assertIn("claude-code: 2건", out)

    def test_one_source_failure_keeps_others(self):
        code, out, _ = self.run_main(["--session", "s2", "--data-dir", self.tmp, "sources=claude-code,codex"],
                                     fetcher=fake_fetcher(failing=("codex",)))
        self.assertEqual(code, 0)
        with open(os.path.join(self.root, "s2", "fetched.json"), encoding="utf-8") as f:
            fetched = json.load(f)
        self.assertFalse(fetched["sources"]["codex"]["ok"])
        self.assertTrue(fetched["sources"]["claude-code"]["ok"])
        self.assertIn("codex: 실패", out)

    def test_bad_args_exit_2_no_files(self):
        code, _, err = self.run_main(["--session", "s3", "--data-dir", self.tmp, "limit=abc"])
        self.assertEqual(code, 2)
        self.assertIn("인자", err)
        self.assertFalse(os.path.exists(os.path.join(self.root, "s3")))

    def test_missing_session_or_bad_session(self):
        self.assertEqual(self.run_main(["--data-dir", self.tmp])[0], 2)
        self.assertEqual(self.run_main(["--session", "../evil", "--data-dir", self.tmp])[0], 2)
        self.assertEqual(self.run_main(["--session", "s4"])[0], 2)

    def test_rerun_removes_stale_result(self):
        d = os.path.join(self.root, "s5")
        os.makedirs(d)
        with open(os.path.join(d, "result.json"), "w") as f:
            f.write("{}")
        self.run_main(["--session", "s5", "--data-dir", self.tmp, "sources=codex", "limit=1"])
        self.assertFalse(os.path.exists(os.path.join(d, "result.json")))


if __name__ == "__main__":
    unittest.main()
