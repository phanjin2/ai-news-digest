"""ai-news-fetch: 소스를 받아 임시 폴더에 원본·보기 파일·대기 표시를 쓴다."""
import json
import os
import re
import sys
from datetime import datetime, timezone

from . import sources as sources_mod
from . import state
from .args import ArgError, parse_args
from .view import render_view

USAGE = ("사용법: ai-news-fetch --session <세션ID> --data-dir <데이터폴더> [이름=값 ...]\n"
         "       ai-news-fetch --probe --data-dir <데이터폴더> [sources=...]")


def tmp_root():
    return os.environ.get("AI_NEWS_TMP_ROOT") or "/tmp/ai-news-digest"


def session_dir(session):
    return os.path.join(tmp_root(), session)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def split_cli(argv):
    """--session, --data-dir, --probe와 나머지(이름=값)를 나눈다."""
    opts, rest, i = {"session": None, "data_dir": None, "probe": False}, [], 0
    while i < len(argv):
        a = argv[i]
        if a in ("--session", "--data-dir"):
            if i + 1 >= len(argv) or not argv[i + 1].strip():
                raise ArgError(f"{a} 뒤에 값이 없다")
            opts[a[2:].replace("-", "_")] = argv[i + 1]
            i += 2
            continue
        if a == "--probe":
            opts["probe"] = True
        else:
            rest.append(a)
        i += 1
    return opts, rest


def probe(data_dir, opts, prober):
    """AI 없이 목록만 받아 본 ID 기록과 대조한다. 기록도 임시 폴더도 건드리지 않는다."""
    new, failed, no_record = {}, [], []
    for name in opts.sources:
        try:
            ids = prober(name)
        except Exception as e:  # noqa: BLE001 — 한 소스 실패가 나머지를 막지 않게
            failed.append(name)
            print(f"{name}: 실패 ({_probe_error(e)})")
            continue
        seen = state.load_seen(data_dir, name)
        if seen is None:
            no_record.append(name)
            new[name] = 0
            print(f"{name}: 기록 없음(첫 실행 전), 목록 {len(ids)}개")
            continue
        known = set(seen)
        new[name] = sum(1 for i in ids if i not in known)
        print(f"{name}: 새 글 {new[name]}개")
    total = sum(new.values())
    print(f"합계: 새 글 {total}개")
    print(json.dumps({"new": new, "total": total, "failed": failed, "no_record": no_record}, ensure_ascii=False))
    return 0


def _probe_error(e):
    from . import http
    if isinstance(e, http.RateLimited):
        return str(e)
    if isinstance(e, http.FetchError):
        return f"가져오기 실패: {e}"
    return f"원문 구조를 읽지 못함 ({type(e).__name__})"


def main(argv, fetcher=None, prober=None):
    fetcher = fetcher or sources_mod.fetch_source
    try:
        cli, rest = split_cli(argv)
        if not cli["data_dir"]:
            raise ArgError("--data-dir가 없다")
        if cli["probe"]:
            return probe(os.path.abspath(os.path.expanduser(cli["data_dir"])), parse_args(rest),
                         prober or sources_mod.probe_ids)
        if not cli["session"]:
            raise ArgError("--session이 없다")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", cli["session"]) or cli["session"] in (".", ".."):
            raise ArgError("--session 값에 쓸 수 없는 글자가 있다")
        opts = parse_args(rest)
    except ArgError as e:
        print(f"인자 오류: {e}\n{USAGE}", file=sys.stderr)
        return 2

    data_dir = os.path.abspath(os.path.expanduser(cli["data_dir"]))
    results = {}
    for name in opts.sources:
        seen = state.load_seen(data_dir, name) if opts.range == "new" else None
        res = fetcher(name, opts.limit) if seen is None else fetcher(name, opts.limit, seen=seen)
        res["had_record"] = seen is not None
        res.setdefault("new_total", None)
        results[name] = res
    fetched = {"generated_at": now_iso(), "session": cli["session"], "options": opts.to_dict(),
               "sources": results}

    d = session_dir(cli["session"])
    os.makedirs(d, exist_ok=True)
    stale = os.path.join(d, "result.json")
    if os.path.exists(stale):
        os.remove(stale)
    write_json(os.path.join(d, "fetched.json"), fetched)
    with open(os.path.join(d, "fetched_view.md"), "w", encoding="utf-8") as f:
        f.write(render_view(fetched))
    write_json(os.path.join(d, "pending.json"), {
        "session": cli["session"], "data_dir": data_dir,
        "options": opts.to_dict(), "created_at": fetched["generated_at"]})

    print("가져오기 끝")
    for name, res in results.items():
        if not res["ok"]:
            print(f"- {name}: 실패 ({res['error']})")
        elif res["had_record"]:
            print(f"- {name}: 새 글 {res['new_total']}개 중 {len(res['items'])}건")
        else:
            print(f"- {name}: {len(res['items'])}건")
    print(f"원본: {os.path.join(d, 'fetched.json')}")
    print(f"보기 파일: {os.path.join(d, 'fetched_view.md')}")
    print(f"결과 초안을 쓸 곳: {os.path.join(d, 'result.json')}")
    return 0
