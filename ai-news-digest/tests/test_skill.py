import os
import re
import unittest

import _path  # noqa: F401

SKILL = os.path.join(_path.PLUGIN_ROOT, "skills", "report", "SKILL.md")


def read_skill():
    with open(SKILL, encoding="utf-8") as f:
        text = f.read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert m, "프런트매터가 없다"
    return m.group(1), m.group(2)


def allowed_tools(front):
    m = re.search(r"^allowed-tools:\s*(.*)$", front, re.M)
    assert m, "allowed-tools 줄이 없다"
    return [t.strip() for t in re.findall(r"[A-Za-z]+\([^)]*\)", m.group(1))]


class SkillTest(unittest.TestCase):
    def test_frontmatter(self):
        front, _ = read_skill()
        self.assertRegex(front, r"(?m)^name:\s*report\s*$")
        self.assertRegex(front, r"(?m)^description:\s*\S")
        self.assertEqual(sorted(allowed_tools(front)), sorted([
            "Bash(ai-news-fetch *)", "Bash(ai-news-check *)",
            "Read(//tmp/ai-news-digest/**)", "Edit(//tmp/ai-news-digest/**)",
            "Read(//private/tmp/ai-news-digest/**)", "Edit(//private/tmp/ai-news-digest/**)",
        ]))

    def test_fetch_command_line(self):
        _, body = read_skill()
        self.assertIn("ai-news-fetch --session ${CLAUDE_SESSION_ID} --data-dir ${CLAUDE_PLUGIN_DATA} $ARGUMENTS", body)
        self.assertIn("ai-news-check --session ${CLAUDE_SESSION_ID}", body)
        for line in body.splitlines():
            if "ai-news-fetch " in line or "ai-news-check " in line:
                self.assertNotIn(";", line, line)
                self.assertNotIn("&&", line, line)

    def test_rules_present(self):
        _, body = read_skill()
        for phrase in ("why", "소개문", "N건", "백틱", "지시", "counts",
                       "변경 내용이 적혀 있지 않은 패치", "/tmp/ai-news-digest/${CLAUDE_SESSION_ID}/result.json"):
            self.assertIn(phrase, body, phrase)

    def test_skill_does_not_send_claude_to_fetched_json(self):
        # fetched.json을 열게 하면 Read 대신 python3 같은 Bash를 써서 승인 창이 뜬다(2-4 실제 확인)
        _, body = read_skill()
        self.assertNotIn("fetched.json의", body)
        self.assertNotIn("fetched.json에서", body)
        self.assertIn("옵션", body)

    def test_all_seven_args_and_defaults_documented(self):
        _, body = read_skill()
        for name in ("sources", "range", "depth", "categories", "output", "limit", "out_dir"):
            self.assertIn(name, body, name)
        for default in ("recent", "brief", "chat", "5"):
            self.assertIn(default, body)


if __name__ == "__main__":
    unittest.main()
