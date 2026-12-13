import os
import unittest

import _path  # noqa: F401
from ai_news.args import ArgError, parse_args


class ArgsTest(unittest.TestCase):
    def test_defaults(self):
        o = parse_args([])
        self.assertEqual(o.sources, ["claude-code", "codex", "anthropic-news", "openai-news"])
        self.assertEqual(o.range, "recent")
        self.assertEqual(o.depth, "brief")
        self.assertEqual(o.categories, ["new", "changed", "fixed", "deprecating", "other"])
        self.assertEqual(o.output, "chat")
        self.assertEqual(o.limit, 5)
        self.assertEqual(o.out_dir, os.path.join(os.getcwd(), "ai-news-reports"))

    def test_comma_values(self):
        o = parse_args(["sources=claude-code,codex", "depth=detail", "limit=2"])
        self.assertEqual(o.sources, ["claude-code", "codex"])
        self.assertEqual(o.depth, "detail")
        self.assertEqual(o.limit, 2)

    def test_all_seven(self):
        o = parse_args(["sources=openai-news", "range=new", "depth=brief", "categories=new,fixed",
                        "output=file", "limit=3", "out_dir=/tmp/x"])
        self.assertEqual(o.range, "new")
        self.assertEqual(o.categories, ["new", "fixed"])
        self.assertEqual(o.output, "file")
        self.assertEqual(o.out_dir, "/tmp/x")
        self.assertEqual(o.to_dict()["limit"], 3)

    def test_bad_args_rejected(self):
        for bad in (["sources=claud-code"], ["limit=0"], ["limit=abc"], ["depth=full"],
                    ["foo=1"], ["(시험)"], ["sources="], ["categories=news"], ["range=all"]):
            with self.subTest(bad=bad):
                with self.assertRaises(ArgError):
                    parse_args(bad)


if __name__ == "__main__":
    unittest.main()
