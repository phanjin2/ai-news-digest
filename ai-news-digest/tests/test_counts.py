import json
import os
import unittest

import _path  # noqa: F401
from ai_news.counts import count_claude_code, count_codex

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


class CountsTest(unittest.TestCase):
    def test_claude_code_prefixes(self):
        body = "\n".join([
            "## What's changed",
            "",
            "- Added X",
            "- [VSCode] Fixed Y",
            "- Windows: Changed Z",
            "- [VSCode] macOS: Fixed W",
            "- Improved cloud sessions: faster",
            "- Self-hosted runner: Removed V",
            "- Deprecated U",
            "- Something else",
        ])
        self.assertEqual(count_claude_code(body),
                         {"new": 1, "changed": 2, "fixed": 2, "deprecating": 2, "other": 1})

    def test_claude_code_fixture_has_no_lost_prefix_lines(self):
        with open(os.path.join(FIX, "claude-code-releases.json"), encoding="utf-8") as f:
            rel = json.load(f)[0]
        c = count_claude_code(rel["body"])
        bullets = sum(1 for ln in rel["body"].splitlines() if ln.startswith(("- ", "* ")))
        self.assertEqual(sum(c.values()), bullets)
        self.assertLess(c["other"], 5)

    def test_codex_headings_skip_changelog(self):
        body = "\n".join([
            "## New Features", "", "- a", "- b", "",
            "## Bug Fixes", "", "- c", "",
            "## Chores", "", "- d", "",
            "## Changelog", "", "Full Changelog: x", "", "- #1 one", "- #2 two", "- #3 three",
        ])
        self.assertEqual(count_codex(body),
                         {"new": 2, "changed": 0, "fixed": 1, "deprecating": 0, "other": 1})

    def test_codex_empty_release(self):
        body = ("\n\n## Changelog\n\nFull Changelog: "
                "https://github.com/openai/codex/compare/rust-v0.177.3...rust-v0.177.4\n\n\n\n")
        self.assertEqual(count_codex(body),
                         {"new": 0, "changed": 0, "fixed": 0, "deprecating": 0, "other": 0})

    def test_codex_deprecation_and_changes(self):
        body = "## Breaking Changes\n- a\n## Improvements\n- b\n- c\n"
        self.assertEqual(count_codex(body),
                         {"new": 0, "changed": 2, "fixed": 0, "deprecating": 1, "other": 0})


if __name__ == "__main__":
    unittest.main()
