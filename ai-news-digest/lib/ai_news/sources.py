"""소스 넷을 받아 같은 모양의 항목으로 맞춘다.

항목 dict: source, id, title, link, date(YYYY-MM-DD), body, body_kind("release_notes"|"article"|"intro"),
릴리스는 counts(다섯 분류 키 전부).
SourceResult: {"ok": bool, "error": str|None, "items": [...], "all_ids": [...]}.
"""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from . import http
from .counts import count_claude_code, count_codex

GITHUB_REPOS = {"claude-code": "anthropics/claude-code", "codex": "openai/codex"}
GITHUB_PER_PAGE = 30
MAX_PAGES = 5
ANTHROPIC_BASE = "https://www.anthropic.com"
ANTHROPIC_NEWS_URL = ANTHROPIC_BASE + "/news"
OPENAI_RSS_URL = "https://openai.com/news/rss.xml"

_COUNTERS = {"claude-code": count_claude_code, "codex": count_codex}


def github_releases_url(source, page, per_page=GITHUB_PER_PAGE):
    return f"https://api.github.com/repos/{GITHUB_REPOS[source]}/releases?per_page={per_page}&page={page}"


# ---------- GitHub Releases ----------

def parse_github_releases(data, source):
    """Releases API 응답(list) -> 정식 릴리스 항목만, 응답 순서(최신 먼저)."""
    if not isinstance(data, list):
        raise ValueError("Releases API 응답이 목록이 아니다")
    items = []
    for r in data:
        if r.get("prerelease") or r.get("draft"):
            continue
        tag = r["tag_name"]
        body = r.get("body") or ""
        items.append({
            "source": source,
            "id": tag,
            "title": (r.get("name") or "").strip() or tag,
            "link": r["html_url"],
            "date": (r.get("published_at") or r.get("created_at") or "")[:10],
            "body": body,
            "body_kind": "release_notes",
            "counts": _COUNTERS[source](body),
        })
    return items


def list_github(source, limit, get, per_page=GITHUB_PER_PAGE, max_pages=MAX_PAGES):
    """정식 릴리스가 limit개 찰 때까지(또는 max_pages까지) 쪽을 넘긴다."""
    found = []
    for page in range(1, max_pages + 1):
        data = json.loads(get(github_releases_url(source, page, per_page)).decode("utf-8"))
        found.extend(parse_github_releases(data, source))
        if not data or len(found) >= limit:
            break
    return found


# ---------- Anthropic 뉴스 ----------

def _parse_list_date(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


class _AnthropicListParser(HTMLParser):
    """'/news/<slug>' 링크와 <time>을 나오는 순서대로 모은다."""

    def __init__(self):
        super().__init__()
        self.events = []
        self._slug = None
        self._in_heading = 0
        self._title = ""
        self._in_time = False
        self._time = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            m = re.fullmatch(r"/news/([^/?#]+)/?", dict(attrs).get("href") or "")
            self._slug = m.group(1) if m else None
            self._title = ""
        elif re.fullmatch(r"h[1-6]", tag) and self._slug:
            self._in_heading += 1
        elif tag == "time":
            self._in_time, self._time = True, ""

    def handle_endtag(self, tag):
        if tag == "a":
            if self._slug:
                self.events.append(("link", self._slug, re.sub(r"\s+", " ", self._title).strip()))
            self._slug = None
        elif re.fullmatch(r"h[1-6]", tag) and self._in_heading:
            self._in_heading -= 1
        elif tag == "time" and self._in_time:
            self._in_time = False
            self.events.append(("time", self._time))

    def handle_data(self, data):
        if self._slug and self._in_heading:
            self._title += data
        if self._in_time:
            self._time += data


def parse_anthropic_list(html):
    """목록 HTML -> [{link, title, date|None}], 처음 나온 순서.

    제목 요소(h1~h6)가 붙은 적이 있는 링크만 글로 본다(분류 링크 /news/product 등은 빠진다).
    날짜는 글 링크 뒤에 처음 나오는 <time>(다음 글 링크 전까지)을 그 글의 날짜 후보로 본다.
    같은 글이 여러 번 나와 후보가 엇갈리면(강조 글) None으로 두어 글 화면에서 읽게 한다.
    """
    p = _AnthropicListParser()
    p.feed(html)
    titles, order = {}, []
    for ev in p.events:
        if ev[0] == "link" and ev[2]:
            if ev[1] not in titles:
                order.append(ev[1])
            titles.setdefault(ev[1], ev[2])
    found, last = {}, None
    for ev in p.events:
        if ev[0] == "link" and ev[1] in titles:
            last = ev[1]
        elif ev[0] == "time" and last:
            d = _parse_list_date(ev[1])
            if d:
                found.setdefault(last, set()).add(d)
            last = None
    dates = {s: next(iter(ds)) for s, ds in found.items() if len(ds) == 1}
    return [{"link": f"{ANTHROPIC_NEWS_URL}/{s}", "title": titles[s], "date": dates.get(s)} for s in order]


class _ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta_date = None
        self.ld = []
        self._in_ld = False
        self._ld_buf = ""
        self._article = 0
        self._main = 0
        self._p = 0
        self._buf = ""
        self.paras_article = []
        self.paras_main = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("property") == "article:published_time":
            self.meta_date = (a.get("content") or "")[:10] or None
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._in_ld, self._ld_buf = True, ""
        elif tag == "article":
            self._article += 1
        elif tag == "main":
            self._main += 1
        elif tag == "p" and (self._article or self._main):
            self._p += 1
            self._buf = ""

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld.append(self._ld_buf)
        elif tag == "article" and self._article:
            self._article -= 1
        elif tag == "main" and self._main:
            self._main -= 1
        elif tag == "p" and self._p:
            self._p -= 1
            text = re.sub(r"\s+", " ", self._buf).strip()
            if text:
                (self.paras_article if self._article else self.paras_main).append(text)

    def handle_data(self, data):
        if self._in_ld:
            self._ld_buf += data
        if self._p:
            self._buf += data


def parse_anthropic_article(html):
    """글 HTML -> (date YYYY-MM-DD 또는 None, 본문 글). 본문은 <article> 안 문단, 없으면 <main> 안 문단."""
    p = _ArticleParser()
    p.feed(html)
    date = p.meta_date
    if not date:
        for raw in p.ld:
            m = re.search(r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})', raw)
            if m:
                date = m.group(1)
                break
    paras = p.paras_article or p.paras_main
    return date, "\n\n".join(paras)


def list_anthropic(get):
    html = get(ANTHROPIC_NEWS_URL).decode("utf-8", "replace")
    entries = parse_anthropic_list(html)
    if not entries:
        raise ValueError("뉴스 목록에서 글 링크를 찾지 못함")
    cache = {}
    for e in entries:
        if not e["date"]:
            cache[e["link"]] = parse_anthropic_article(get(e["link"]).decode("utf-8", "replace"))
            e["date"] = cache[e["link"]][0]
    items = [{"source": "anthropic-news", "id": e["link"], "title": e["title"], "link": e["link"],
              "date": e["date"] or "", "body": None, "body_kind": "article", "_cache": cache.get(e["link"])}
             for e in entries]
    items.sort(key=lambda i: i["date"], reverse=True)
    return items


def enrich_anthropic(item, get):
    """고른 글만 글 화면에서 본문과 날짜를 받는다."""
    cached = item.pop("_cache", None)
    date, text = cached or parse_anthropic_article(get(item["link"]).decode("utf-8", "replace"))
    item["body"] = text
    if date:
        item["date"] = date
    return item


# ---------- OpenAI 뉴스 ----------

def _strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def parse_openai_rss(xml_bytes):
    """RSS -> 항목(소개문만), 게시일 최신 먼저. 글 화면은 열지 않는다."""
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.findall("./channel/item"):
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or "").strip() or link
        try:
            d = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            d = ""
        items.append({"source": "openai-news", "id": guid, "title": (it.findtext("title") or "").strip(),
                      "link": link, "date": d, "body": _strip_tags(it.findtext("description")),
                      "body_kind": "intro"})
    items.sort(key=lambda i: i["date"], reverse=True)
    return items


# ---------- 공통 ----------

def list_candidates(name, limit, get):
    """소스의 후보 목록(최신 먼저)과 이번에 본 전체 ID. 본문은 아직 없을 수 있다."""
    if name in GITHUB_REPOS:
        items = list_github(name, limit, get)
    elif name == "anthropic-news":
        items = list_anthropic(get)
    elif name == "openai-news":
        items = parse_openai_rss(get(OPENAI_RSS_URL))
    else:
        raise ValueError(f"모르는 소스: {name}")
    return items, [i["id"] for i in items]


def newest(candidates, limit):
    return candidates[:limit]


def oldest_new(candidates, seen, limit):
    """기록에 없는 것만, 게시 날짜가 오래된 것부터 limit개. (고른 것, 새 글 전체 수)"""
    seen = set(seen)
    fresh = [c for c in candidates if c["id"] not in seen]
    # 목록은 최신 먼저이므로 뒤집으면 같은 날짜 안에서도 오래된 것이 앞에 온다.
    ordered = sorted(reversed(fresh), key=lambda c: c["date"] or "")
    return ordered[:limit], len(fresh)


def fetch_source(name, limit, get=None, seen=None):
    """소스 하나를 받아 SourceResult로. 실패해도 예외를 내지 않는다.

    seen이 None이면 최근 limit개(recent, 또는 기록 없는 첫 range=new).
    seen이 있으면 기록에 없는 것 중 오래된 것부터 limit개(range=new)이고 new_total에 새 글 전체 수를 적는다.
    """
    get = get or http.get
    try:
        candidates, all_ids = list_candidates(name, limit, get)
        new_total = None
        if seen is None:
            chosen = newest(candidates, limit)
        else:
            chosen, new_total = oldest_new(candidates, seen, limit)
        for it in chosen:
            if name == "anthropic-news":
                enrich_anthropic(it, get)
            it.pop("_cache", None)
        return {"ok": True, "error": None, "items": chosen, "all_ids": all_ids, "new_total": new_total}
    except http.RateLimited as e:
        return {"ok": False, "error": str(e), "items": [], "all_ids": []}
    except http.FetchError as e:
        return {"ok": False, "error": f"가져오기 실패: {e}", "items": [], "all_ids": []}
    except (ValueError, KeyError, TypeError, ET.ParseError) as e:
        return {"ok": False, "error": f"원문 구조를 읽지 못함 ({type(e).__name__})", "items": [], "all_ids": []}


PROBE_PER_PAGE = 10


def probe_ids(name, get=None):
    """--probe용: 목록의 ID만 가볍게 받는다. GitHub는 작은 첫 쪽 하나, Anthropic은 글 화면을 열지 않는다."""
    get = get or http.get
    if name in GITHUB_REPOS:
        data = json.loads(get(github_releases_url(name, 1, PROBE_PER_PAGE)).decode("utf-8"))
        return [i["id"] for i in parse_github_releases(data, name)]
    if name == "anthropic-news":
        entries = parse_anthropic_list(get(ANTHROPIC_NEWS_URL).decode("utf-8", "replace"))
        if not entries:
            raise ValueError("뉴스 목록에서 글 링크를 찾지 못함")
        return [e["link"] for e in entries]
    if name == "openai-news":
        return [i["id"] for i in parse_openai_rss(get(OPENAI_RSS_URL))]
    raise ValueError(f"모르는 소스: {name}")
