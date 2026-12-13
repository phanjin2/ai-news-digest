import json
import os
import tempfile
import unittest

import _path  # noqa: F401
from ai_news import state


class StateTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()

    def test_atomic_save_and_load(self):
        self.assertIsNone(state.load_seen(self.data, "codex"))
        state.save_seen(self.data, "codex", ["a", "b"])
        self.assertEqual(state.load_seen(self.data, "codex"), ["a", "b"])
        path = os.path.join(self.data, "seen", "codex.json")
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["ids"], ["a", "b"])
        self.assertRegex(saved["updated_at"], r"^\d{4}-\d{2}-\d{2}T")
        self.assertEqual(os.listdir(os.path.dirname(path)), ["codex.json"])  # 임시 파일이 남지 않는다

    def test_cap_5000(self):
        self.assertGreaterEqual(state.MAX_IDS, 5000)
        ids = [f"id{n}" for n in range(6000)]
        state.save_seen(self.data, "openai-news", ids)
        self.assertEqual(state.load_seen(self.data, "openai-news"), ids[:state.MAX_IDS])

    def test_corrupt_seen_treated_as_missing(self):
        os.makedirs(os.path.join(self.data, "seen"))
        for bad in ("{깨진", '{"ids": "x"}', "[]"):
            with open(os.path.join(self.data, "seen", "codex.json"), "w", encoding="utf-8") as f:
                f.write(bad)
            self.assertIsNone(state.load_seen(self.data, "codex"), bad)
        state.save_seen(self.data, "codex", ["a"])
        self.assertEqual(state.load_seen(self.data, "codex"), ["a"])

    def test_merge_keeps_order_and_dedupes(self):
        self.assertEqual(state.merge_ids(["c", "a"], ["a", "b"], None), ["c", "a", "b"])
        self.assertEqual(state.merge_ids(["c"], None, ["c", "x", "y"]), ["c", "x", "y"])


if __name__ == "__main__":
    unittest.main()
