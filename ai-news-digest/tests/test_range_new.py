import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import _path  # noqa: F401
from ai_news import check, fetch, sources, state

SESSION = "rn-1"


def candidates(n):
    """최신 먼저. id r<n-1> … r0, 날짜는 r0이 가장 오래됨."""
    return [{"source": "codex", "id": f"r{i}", "title": f"r{i}", "link": f"https://x/r{i}",
             "date": f"2026-12-{i + 1:02d}", "body": "- Added a", "body_kind": "release_notes",
             "counts": {"new": 1, "changed": 0, "fixed": 0, "deprecating": 0, "other": 0}}
            for i in reversed(range(n))]


def fake_fetcher(n):
    def f(name, limit, seen=None):
        with mock.patch.object(sources, "list_candidates",
                               lambda *_a, **_k: (candidates(n), [c["id"] for c in candidates(n)])):
            return sources.fetch_source(name, limit, get=lambda u: b"", seen=seen)
    return f


def result_for(fetched):
    items = []
    for res in fetched["sources"].values():
        for it in res["items"]:
            items.append({k: it[k] for k in ("source", "id", "title", "link", "date", "counts")} |
                         {"category": "new", "headline": "새 기능", "lead": "새 기능이 생겼다.", "why": "쓸 수 있다."})
    return {"generated_at": fetched["generated_at"], "items": items}


class RangeNewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "root")
        self.data = os.path.join(self.tmp, "data")
        self.env = mock.patch.dict(os.environ, {"AI_NEWS_TMP_ROOT": self.root})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def run_fetch(self, n, limit=5, rng="new"):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = fetch.main(["--session", SESSION, "--data-dir", self.data, "sources=codex",
                               f"range={rng}", f"limit={limit}"], fetcher=fake_fetcher(n))
        self.assertEqual(code, 0)
        with open(os.path.join(self.root, SESSION, "fetched.json"), encoding="utf-8") as f:
            return json.load(f)

    def finish(self, fetched, result=None, active=False):
        with open(os.path.join(self.root, SESSION, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result if result is not None else result_for(fetched), f)
        stdin = io.StringIO(json.dumps({"session_id": SESSION, "stop_hook_active": active}))
        with mock.patch("sys.stdin", stdin), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return check.main(["--hook"])

    def ids(self, fetched):
        return [i["id"] for i in fetched["sources"]["codex"]["items"]]

    def test_first_run_uses_recent_and_baseline(self):
        f = self.run_fetch(8, limit=3)
        self.assertEqual(self.ids(f), ["r7", "r6", "r5"])
        self.assertFalse(f["sources"]["codex"]["had_record"])
        self.assertIsNone(state.load_seen(self.data, "codex"))  # 확정 전에는 기록 없음
        self.assertEqual(self.finish(f), 0)
        self.assertEqual(sorted(state.load_seen(self.data, "codex")), sorted(f"r{i}" for i in range(8)))

    def test_oldest_first_when_more_than_limit(self):
        state.save_seen(self.data, "codex", ["r1", "r0"])
        f = self.run_fetch(9, limit=5)  # 새 글 r2..r8 = 7개
        self.assertTrue(f["sources"]["codex"]["had_record"])
        self.assertEqual(f["sources"]["codex"]["new_total"], 7)
        self.assertEqual(self.ids(f), ["r2", "r3", "r4", "r5", "r6"])
        self.assertEqual(self.finish(f), 0)
        seen = state.load_seen(self.data, "codex")
        self.assertEqual(sorted(seen), sorted(f"r{i}" for i in range(7)))  # r7, r8은 다음 실행 몫
        f2 = self.run_fetch(9, limit=5)
        self.assertEqual(self.ids(f2), ["r7", "r8"])

    def test_range_new_no_new_items(self):
        state.save_seen(self.data, "codex", [f"r{i}" for i in range(4)])
        f = self.run_fetch(4)
        self.assertEqual(self.ids(f), [])
        with open(os.path.join(self.root, SESSION, "fetched_view.md"), encoding="utf-8") as fv:
            self.assertIn("새 소식 없음", fv.read())
        self.assertEqual(self.finish(f), 0)
        self.assertEqual(state.load_seen(self.data, "codex"), [f"r{i}" for i in range(4)])

    def test_failed_check_does_not_touch_seen(self):
        state.save_seen(self.data, "codex", ["r0"])
        f = self.run_fetch(3)
        bad = result_for(f)
        bad["items"].pop()
        self.assertEqual(self.finish(f, bad, active=False), 2)
        self.assertEqual(self.finish(f, bad, active=True), 0)
        self.assertEqual(state.load_seen(self.data, "codex"), ["r0"])

    def test_recent_also_records_on_finalize(self):
        f = self.run_fetch(4, limit=2, rng="recent")
        self.assertEqual(self.ids(f), ["r3", "r2"])
        self.assertEqual(self.finish(f), 0)
        self.assertEqual(sorted(state.load_seen(self.data, "codex")), ["r0", "r1", "r2", "r3"])


if __name__ == "__main__":
    unittest.main()
