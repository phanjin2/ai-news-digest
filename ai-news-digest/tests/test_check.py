import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import _path  # noqa: F401
from ai_news import check

ZERO = {"new": 0, "changed": 0, "fixed": 0, "deprecating": 0, "other": 0}


def make_fetched():
    return {
        "generated_at": "2026-12-13T06:48:28Z",
        "options": {"sources": ["claude-code", "codex", "anthropic-news", "openai-news"], "output": "chat"},
        "sources": {
            "claude-code": {"ok": True, "error": None, "items": [{
                "source": "claude-code", "id": "v2.1.346", "title": "v2.1.346",
                "link": "https://github.com/anthropics/claude-code/releases/tag/v2.1.346", "date": "2026-12-11",
                "body": "- Added a\n- Fixed b\n- Fixed c", "body_kind": "release_notes",
                "counts": {"new": 1, "changed": 0, "fixed": 2, "deprecating": 0, "other": 0}}]},
            "codex": {"ok": True, "error": None, "items": [{
                "source": "codex", "id": "rust-v0.177.4", "title": "0.177.4",
                "link": "https://github.com/openai/codex/releases/tag/rust-v0.177.4", "date": "2026-12-12",
                "body": "## Changelog", "body_kind": "release_notes", "counts": dict(ZERO)}]},
            "anthropic-news": {"ok": False, "error": "가져오기 실패: 연결 실패", "items": []},
            "openai-news": {"ok": True, "error": None, "items": [{
                "source": "openai-news", "id": "https://openai.com/index/mozilla",
                "title": "How Mozilla used GPT-6 Cyber to find 146 Firefox bugs",
                "link": "https://openai.com/index/mozilla", "date": "2026-12-11",
                "body": "Mozilla reported finding 146 Firefox bugs.", "body_kind": "intro"}]},
        },
    }


def make_result():
    return {"generated_at": "2026-12-13T06:48:28Z", "items": [
        {"source": "claude-code", "id": "v2.1.346", "title": "v2.1.346",
         "link": "https://github.com/anthropics/claude-code/releases/tag/v2.1.346", "date": "2026-12-11",
         "counts": {"new": 1, "changed": 0, "fixed": 2, "deprecating": 0, "other": 0},
         "category": "fixed", "headline": "Esc 뒤 다음 메시지를 무시하던 문제 수정",
         "lead": "v2.1.346에서 /compact 뒤 Esc를 누르면 생기던 문제를 고쳤다.", "why": "중단 뒤에도 대화가 이어진다."},
        {"source": "codex", "id": "rust-v0.177.4", "title": "0.177.4",
         "link": "https://github.com/openai/codex/releases/tag/rust-v0.177.4", "date": "2026-12-12",
         "counts": dict(ZERO), "category": "other", "headline": "변경 내용이 적혀 있지 않은 패치",
         "lead": "릴리스 노트에 Changelog 링크만 있다.", "why": "원문에 적힌 변경이 없다."},
        {"source": "openai-news", "id": "https://openai.com/index/mozilla",
         "title": "How Mozilla used GPT-6 Cyber to find 146 Firefox bugs",
         "link": "https://openai.com/index/mozilla", "date": "2026-12-11", "category": "other",
         "headline": "Mozilla, GPT-6 Cyber로 Firefox 버그를 찾은 사례",
         "lead": "Mozilla가 GPT-6 Cyber로 Firefox 버그 146개를 찾았다고 밝혔다.", "why": ""},
    ]}


def item(result, source):
    return next(i for i in result["items"] if i["source"] == source)


class CheckResultTest(unittest.TestCase):
    def assertViolation(self, result, *phrases):
        v = check.check_result(result, make_fetched())
        self.assertTrue(v, "위반이 없다")
        joined = "\n".join(v)
        for p in phrases:
            self.assertIn(p, joined)

    def test_pass(self):
        self.assertEqual(check.check_result(make_result(), make_fetched()), [])

    def test_missing_item(self):
        r = make_result()
        r["items"] = [i for i in r["items"] if i["source"] != "codex"]
        self.assertViolation(r, "빠진 항목", "rust-v0.177.4")

    def test_extra_item(self):
        r = make_result()
        extra = copy.deepcopy(item(r, "codex"))
        extra["id"] = "rust-v9.9.9"
        r["items"].append(extra)
        self.assertViolation(r, "원본에 없는 항목", "rust-v9.9.9")

    def test_duplicate_item(self):
        r = make_result()
        r["items"].append(copy.deepcopy(item(r, "codex")))
        self.assertViolation(r, "중복", "rust-v0.177.4")

    def test_field_mismatch(self):
        for field in ("link", "title", "date"):
            r = make_result()
            item(r, "openai-news")[field] = "바뀐 값"
            self.assertViolation(r, field)

    def test_bad_category(self):
        r = make_result()
        item(r, "openai-news")["category"] = "news"
        self.assertViolation(r, "category")

    def test_empty_headline_and_lead(self):
        for field in ("headline", "lead"):
            r = make_result()
            item(r, "openai-news")[field] = "  "
            self.assertViolation(r, field)

    def test_backtick_headline(self):
        r = make_result()
        item(r, "claude-code")["headline"] = "`/compact` 뒤 Esc 문제 수정"
        self.assertViolation(r, "백틱")

    def test_number_in_release_text(self):
        for field, text in (("lead", "버그 11건 수정"), ("headline", "12개의 기능 추가"),
                            ("why", "3 가지가 바뀌었다"), ("lead", "수정 1,234건")):
            r = make_result()
            item(r, "claude-code")[field] = text
            self.assertViolation(r, "수", field)

    def test_number_allowed_in_news_and_versions(self):
        r = make_result()
        item(r, "claude-code")["headline"] = "v2.1.346에서 GPT-6.3 연결과 3개월 보관 기능 추가"
        self.assertEqual(check.check_result(r, make_fetched()), [])

    def test_counts_must_match_source(self):
        r = make_result()
        item(r, "claude-code")["counts"]["fixed"] = 3
        self.assertViolation(r, "counts")
        r = make_result()
        del item(r, "claude-code")["counts"]
        self.assertViolation(r, "counts")

    def test_news_must_not_have_counts(self):
        r = make_result()
        item(r, "openai-news")["counts"] = dict(ZERO)
        self.assertViolation(r, "counts")

    def test_zero_count_category_rejected(self):
        r = make_result()
        item(r, "claude-code")["category"] = "changed"
        self.assertViolation(r, "changed", "0")

    def test_all_zero_requires_other(self):
        r = make_result()
        item(r, "codex")["category"] = "fixed"
        self.assertViolation(r, "other")

    def test_openai_why_must_be_empty(self):
        r = make_result()
        item(r, "openai-news")["why"] = "보안 팀에 중요하다."
        self.assertViolation(r, "why", "소개문")

    def test_failed_source_not_required(self):
        # anthropic-news는 원본에서 실패했으므로 결과에 없어도 통과(test_pass가 그 경우)
        r = make_result()
        r["items"].append({"source": "anthropic-news", "id": "x", "title": "x", "link": "x", "date": "x",
                           "category": "new", "headline": "x", "lead": "x", "why": "x"})
        self.assertViolation(r, "원본에 없는 항목")

    def test_bad_shape(self):
        self.assertTrue(check.check_result({"items": "no"}, make_fetched()))
        self.assertTrue(check.check_result([], make_fetched()))
        r = make_result()
        r["items"].append("문자열")
        self.assertTrue(check.check_result(r, make_fetched()))


class ServerModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.res = os.path.join(self.tmp, "20261213T064828Z.json")
        self.fet = os.path.join(self.tmp, "20261213T064828Z.fetched.json")
        with open(self.fet, "w", encoding="utf-8") as f:
            json.dump(make_fetched(), f, ensure_ascii=False)

    def run_main(self, result):
        with open(self.res, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = check.main([self.res, self.fet])
        return code, out.getvalue(), err.getvalue()

    def test_server_mode_exit_codes(self):
        code, out, _ = self.run_main(make_result())
        self.assertEqual(code, 0)
        self.assertIn("검사 통과", out)
        r = make_result()
        r["items"].pop()
        code, _, err = self.run_main(r)
        self.assertEqual(code, 1)
        self.assertIn("빠진 항목", err)
        self.assertEqual(sorted(os.listdir(self.tmp)), sorted([os.path.basename(self.res), os.path.basename(self.fet)]))

    def test_unreadable_file(self):
        with open(self.res, "w", encoding="utf-8") as f:
            f.write("{깨진")
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            code = check.main([self.res, self.fet])
        self.assertEqual(code, 1)
        self.assertIn("읽을 수 없다", err.getvalue())

    def test_usage_error(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(check.main([]), 2)


if __name__ == "__main__":
    unittest.main()
