"""릴리스 원문 항목 세기. 수는 코드가 센다(Claude가 세지 않는다)."""
import re

from . import CATEGORIES

CATEGORY_WORDS = {
    "Added": "new",
    "Changed": "changed", "Improved": "changed", "Updated": "changed",
    "Fixed": "fixed",
    "Deprecated": "deprecating", "Removed": "deprecating",
}
_BULLET = re.compile(r"^[-*]\s+(.*)$")
_BRACKET = re.compile(r"^\[[^\]]*\]\s*")
_NAME_COLON = re.compile(r"^[A-Za-z][\w./+-]*(?:\s+[\w./+-]+){0,3}:\s+")
_HEADING = re.compile(r"^#{2,3}\s+(.*?)\s*$")


def _zero():
    return {c: 0 for c in CATEGORIES}


def _first_word(text):
    m = re.match(r"[A-Za-z]+", text)
    return m.group(0) if m else ""


def strip_prefixes(text):
    """'[VSCode] macOS: Fixed x' -> 'Fixed x'. 분류 낱말로 시작하면 멈춘다."""
    t = text.strip()
    while True:
        if _first_word(t) in CATEGORY_WORDS:
            return t
        m = _BRACKET.match(t) or _NAME_COLON.match(t)
        if not m:
            return t
        t = t[m.end():].strip()


def classify_claude_code_line(text):
    return CATEGORY_WORDS.get(_first_word(strip_prefixes(text)), "other")


def count_claude_code(body):
    c = _zero()
    for line in (body or "").splitlines():
        m = _BULLET.match(line)
        if m:
            c[classify_claude_code_line(m.group(1))] += 1
    return c


def codex_heading_category(heading):
    """소제목 -> 분류. 'Changelog'면 None(여기서부터 세지 않는다)."""
    h = heading.strip().lower()
    if h.startswith("changelog"):
        return None
    if "new feature" in h:
        return "new"
    if "bug fix" in h or h.startswith("fix"):
        return "fixed"
    if "deprecat" in h or "remov" in h or "breaking" in h:
        return "deprecating"
    if "improvement" in h or "change" in h:
        return "changed"
    return "other"


def count_codex(body):
    c = _zero()
    current = False  # False: 소제목 전, None: Changelog 뒤
    for line in (body or "").splitlines():
        hm = _HEADING.match(line)
        if hm:
            current = codex_heading_category(hm.group(1))
            if current is None:
                break
            continue
        if current and _BULLET.match(line):
            c[current] += 1
    return c
