"""스킬 인자(이름=값) 파싱. 이름과 값은 C2.md "플러그인 요구사항"에 고정돼 있다."""
import os
import re
from dataclasses import asdict, dataclass, field

from . import CATEGORIES, SOURCES

RANGES = ("recent", "new")
DEPTHS = ("brief", "detail")
OUTPUTS = ("chat", "file")
LIMIT_MIN, LIMIT_MAX = 1, 50
NAMES = ("sources", "range", "depth", "categories", "output", "limit", "out_dir")


class ArgError(ValueError):
    """잘못된 인자. 메시지는 사람이 읽는 한국어."""


@dataclass
class Options:
    sources: list = field(default_factory=lambda: list(SOURCES))
    range: str = "recent"
    depth: str = "brief"
    categories: list = field(default_factory=lambda: list(CATEGORIES))
    output: str = "chat"
    limit: int = 5
    out_dir: str = ""

    def to_dict(self):
        return asdict(self)


def _list(name, value, allowed):
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if not parts:
        raise ArgError(f"{name}에 값이 없다. 쓸 수 있는 값: {', '.join(allowed)}")
    out = []
    for p in parts:
        if p not in allowed:
            raise ArgError(f"{name}의 값 '{p}'는 쓸 수 없다. 쓸 수 있는 값: {', '.join(allowed)}")
        if p not in out:
            out.append(p)
    return out


def _one(name, value, allowed):
    if value not in allowed:
        raise ArgError(f"{name}의 값 '{value}'는 쓸 수 없다. 쓸 수 있는 값: {', '.join(allowed)}")
    return value


def parse_args(tokens):
    """['sources=a,b', 'limit=2', ...] -> Options. 잘못되면 ArgError."""
    o = Options(out_dir=os.path.join(os.getcwd(), "ai-news-reports"))
    for tok in tokens:
        m = re.fullmatch(r"([a-z_]+)=(.*)", tok.strip())
        if not m:
            raise ArgError(f"'{tok}'는 이름=값 꼴이 아니다. 쓸 수 있는 이름: {', '.join(NAMES)}")
        name, value = m.group(1), m.group(2).strip()
        if name == "sources":
            o.sources = _list(name, value, SOURCES)
        elif name == "categories":
            o.categories = _list(name, value, CATEGORIES)
        elif name == "range":
            o.range = _one(name, value, RANGES)
        elif name == "depth":
            o.depth = _one(name, value, DEPTHS)
        elif name == "output":
            o.output = _one(name, value, OUTPUTS)
        elif name == "limit":
            if not re.fullmatch(r"\d+", value) or not LIMIT_MIN <= int(value) <= LIMIT_MAX:
                raise ArgError(f"limit은 {LIMIT_MIN}~{LIMIT_MAX} 사이 정수여야 한다. 받은 값: '{value}'")
            o.limit = int(value)
        elif name == "out_dir":
            if not value:
                raise ArgError("out_dir에 폴더 경로가 없다")
            o.out_dir = os.path.abspath(os.path.expanduser(value))
        else:
            raise ArgError(f"'{name}'는 없는 인자다. 쓸 수 있는 이름: {', '.join(NAMES)}")
    return o
