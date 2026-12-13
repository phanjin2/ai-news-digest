import json
import os
import unittest

import _path  # noqa: F401

MANIFEST = os.path.join(_path.PLUGIN_ROOT, ".claude-plugin", "plugin.json")


def load_manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)


class ManifestTest(unittest.TestCase):
    def test_plugin_json_fields(self):
        m = load_manifest()
        self.assertEqual(m["name"], "ai-news-digest")
        self.assertEqual(m["version"], "0.1.0")
        self.assertIsInstance(m["description"], str)
        self.assertTrue(m["description"].strip())
        self.assertIsInstance(m["author"]["name"], str)
        self.assertTrue(m["author"]["name"].strip())

    def test_version_matches_package(self):
        import ai_news
        self.assertEqual(ai_news.__version__, load_manifest()["version"])

    def test_package_constants(self):
        import ai_news
        self.assertEqual(ai_news.USER_AGENT, "ai-news-digest/0.1")
        self.assertEqual(ai_news.CATEGORIES, ("new", "changed", "fixed", "deprecating", "other"))
        self.assertEqual(ai_news.SOURCES, ("claude-code", "codex", "anthropic-news", "openai-news"))

    def test_license_mit(self):
        self.assertEqual(load_manifest()["license"], "MIT")
        with open(os.path.join(_path.PLUGIN_ROOT, "LICENSE"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("MIT License"))
        self.assertIn(load_manifest()["author"]["name"], text)

    def test_readme_mentions_args(self):
        with open(os.path.join(_path.PLUGIN_ROOT, "README.md"), encoding="utf-8") as f:
            text = f.read()
        for word in ("sources", "range", "depth", "categories", "output", "limit", "out_dir",
                     "python3", "WSL", "Linux", "--probe", "ai-news-digest@hanjinny-news"):
            self.assertIn(word, text, word)

    def test_marketplace(self):
        path = os.path.join(_path.PLUGIN_ROOT, "..", ".claude-plugin", "marketplace.json")
        with open(path, encoding="utf-8") as f:
            mk = json.load(f)
        self.assertEqual(mk["name"], "hanjinny-news")
        self.assertTrue(mk["owner"]["name"].strip())
        self.assertEqual(len(mk["plugins"]), 1)
        self.assertEqual(mk["plugins"][0]["name"], "ai-news-digest")
        self.assertEqual(mk["plugins"][0]["source"], "./ai-news-digest")
        if "version" in mk["plugins"][0]:
            self.assertEqual(mk["plugins"][0]["version"], load_manifest()["version"])


if __name__ == "__main__":
    unittest.main()
