import json
import os
import unittest

import _path  # noqa: F401
from ai_news import sources
from ai_news.http import FetchError, RateLimited

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def read(name, mode="r"):
    if mode == "rb":
        with open(os.path.join(FIX, name), "rb") as f:
            return f.read()
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def gh_release(tag, pre=False, date="2026-12-01T00:00:00Z", body="- Added x"):
    return {"tag_name": tag, "name": tag, "prerelease": pre, "draft": False,
            "html_url": f"https://github.com/o/r/releases/tag/{tag}", "published_at": date, "body": body}


class GithubTest(unittest.TestCase):
    def test_github_stable_only(self):
        items = sources.parse_github_releases(json.loads(read("codex-releases-p1.json")), "codex")
        tags = [i["id"] for i in items]
        self.assertEqual(tags, ["rust-v0.177.4", "rust-v0.177.3", "rust-v0.177.0"])
        it = items[0]
        self.assertEqual(it["source"], "codex")
        self.assertEqual(it["body_kind"], "release_notes")
        self.assertEqual(it["date"], "2026-12-12")
        self.assertEqual(it["link"], "https://github.com/openai/codex/releases/tag/rust-v0.177.4")
        self.assertEqual(it["title"], "0.177.4")
        self.assertEqual(it["counts"], {"new": 0, "changed": 0, "fixed": 0, "deprecating": 0, "other": 0})
        self.assertEqual(items[1]["counts"]["new"], 1)

    def test_claude_code_fixture(self):
        items = sources.parse_github_releases(json.loads(read("claude-code-releases.json")), "claude-code")
        self.assertEqual(items[0]["id"], "v2.1.346")
        self.assertEqual(items[0]["date"], "2026-12-11")
        self.assertGreater(items[0]["counts"]["fixed"], 0)

    def test_codex_pages_until_limit(self):
        pages = {1: [gh_release("a1", pre=True), gh_release("s1")],
                 2: [gh_release("s2"), gh_release("a2", pre=True), gh_release("s3")]}
        calls = []

        def get(url):
            calls.append(url)
            n = int(url.rsplit("page=", 1)[1])
            return json.dumps(pages.get(n, [])).encode()

        res = sources.fetch_source("codex", 3, get=get)
        self.assertTrue(res["ok"])
        self.assertEqual([i["id"] for i in res["items"]], ["s1", "s2", "s3"])
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("api.github.com/repos/openai/codex/releases" in c for c in calls))

    def test_codex_page_cap(self):
        calls = []

        def get(url):
            calls.append(url)
            return json.dumps([gh_release("a", pre=True)]).encode()

        res = sources.fetch_source("codex", 3, get=get)
        self.assertTrue(res["ok"])
        self.assertEqual(res["items"], [])
        self.assertEqual(len(calls), sources.MAX_PAGES)

    def test_rate_limited_not_retried(self):
        calls = []

        def get(url):
            calls.append(url)
            raise RateLimited("GitHub API 한도")

        res = sources.fetch_source("claude-code", 2, get=get)
        self.assertFalse(res["ok"])
        self.assertIn("한도", res["error"])
        self.assertEqual(len(calls), 1)


class AnthropicTest(unittest.TestCase):
    def test_anthropic_list_skips_category_links(self):
        entries = sources.parse_anthropic_list(read("anthropic-news.html"))
        links = [e["link"] for e in entries]
        self.assertNotIn("https://www.anthropic.com/news/announcements", links)
        self.assertNotIn("https://www.anthropic.com/news/product", links)
        self.assertIn("https://www.anthropic.com/news/joint-statement-cryptography", links)
        self.assertEqual(len(links), len(set(links)))
        by = {e["link"]: e for e in entries}
        # 두 번 나오며 날짜가 엇갈리는 강조 글은 목록 날짜를 믿지 않는다(None → 글 화면에서 읽음)
        self.assertIsNone(by["https://www.anthropic.com/news/joint-statement-cryptography"]["date"])
        rr = by["https://www.anthropic.com/news/risk-report-updates"]
        self.assertEqual(rr["date"], "2026-12-10")
        self.assertTrue(rr["title"].startswith("Updating the alignment and AI R&D"))

    def test_anthropic_article_date(self):
        date, text = sources.parse_anthropic_article(read("anthropic-article.html"))
        self.assertEqual(date, "2026-12-05")
        self.assertIn("while testing unreleased models", text)
        self.assertNotIn("Redeploying Fable 5", text)

    def test_anthropic_sorted_by_date(self):
        listing = """
        <a href="/news/old"><h3>Old post</h3></a><a href="/news/policy">Policy</a><time>Nov 1, 2026</time>
        <a href="/news/hero"><h2>Hero post</h2></a>
        <a href="/news/mid"><h3>Mid post</h3></a><time>Dec 3, 2026</time>
        """
        article = ('<html><head><meta property="article:published_time" content="2026-12-09T00:00:00.000Z"/>'
                   '</head><body><article><p>Body of {slug}.</p></article></body></html>')
        calls = []

        def get(url):
            calls.append(url)
            if url == sources.ANTHROPIC_NEWS_URL:
                return listing.encode()
            return article.replace("{slug}", url.rsplit("/", 1)[1]).encode()

        res = sources.fetch_source("anthropic-news", 2, get=get)
        self.assertTrue(res["ok"])
        self.assertEqual([i["title"] for i in res["items"]], ["Hero post", "Mid post"])
        self.assertEqual(res["items"][0]["date"], "2026-12-09")
        self.assertEqual(res["items"][0]["body_kind"], "article")
        self.assertIn("Body of hero.", res["items"][0]["body"])
        self.assertEqual(res["items"][0]["id"], "https://www.anthropic.com/news/hero")
        self.assertEqual(len(res["all_ids"]), 3)
        self.assertNotIn("https://www.anthropic.com/news/old", calls)


    def test_anthropic_conflicting_list_dates_use_article(self):
        listing = """
        <a href="/news/hero"><h2>Hero</h2></a><a href="/news/policy">P</a><time>Oct 7, 2026</time>
        <a href="/news/other"><h3>Other</h3></a><time>Dec 2, 2026</time>
        <a href="/news/hero"><h3>Hero</h3></a><time>Dec 5, 2026</time>
        """
        article = ('<html><head><meta property="article:published_time" content="2026-12-05T00:00:00Z"/>'
                   '</head><body><article><p>x</p></article></body></html>')

        def get(url):
            return (listing if url == sources.ANTHROPIC_NEWS_URL else article).encode()

        res = sources.fetch_source("anthropic-news", 1, get=get)
        self.assertEqual(res["items"][0]["id"], "https://www.anthropic.com/news/hero")
        self.assertEqual(res["items"][0]["date"], "2026-12-05")


class OpenAITest(unittest.TestCase):
    def test_openai_rss(self):
        items = sources.parse_openai_rss(read("openai-rss.xml", "rb"))
        self.assertEqual(len(items), 20)
        it = items[0]
        self.assertEqual(it["id"], "https://openai.com/index/introducing-gpt-6-3-astra")
        self.assertEqual(it["link"], it["id"])
        self.assertEqual(it["date"], "2026-12-11")
        self.assertEqual(it["body_kind"], "intro")
        self.assertNotIn("counts", it)
        self.assertTrue(it["body"])

    def test_openai_never_opens_article(self):
        calls = []

        def get(url):
            calls.append(url)
            return read("openai-rss.xml", "rb")

        res = sources.fetch_source("openai-news", 2, get=get)
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(calls, ["https://openai.com/news/rss.xml"])
        self.assertEqual(len(res["all_ids"]), 20)


class FailureTest(unittest.TestCase):
    def test_fetch_error_marks_source_failed(self):
        def get(url):
            raise FetchError("연결 실패")

        res = sources.fetch_source("openai-news", 2, get=get)
        self.assertFalse(res["ok"])
        self.assertEqual(res["items"], [])
        self.assertIn("연결 실패", res["error"])

    def test_broken_structure_marks_source_failed(self):
        res = sources.fetch_source("claude-code", 2, get=lambda url: b"<html>not json</html>")
        self.assertFalse(res["ok"])
        self.assertTrue(res["error"])


if __name__ == "__main__":
    unittest.main()
