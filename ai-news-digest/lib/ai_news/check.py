"""ai-news-check: 결과 파일을 가져온 원본과 대조한다.

모드 세 가지
- ai-news-check <결과파일> <원본파일> : 서버 재검사. 검사만 한다. 통과 0, 걸림 1.
- ai-news-check --session <세션ID>    : 스킬의 직접 검사. 임시 폴더의 result.json/fetched.json을 검사만 한다. 0/1.
- ai-news-check --hook               : Stop 훅. stdin JSON(session_id, stop_hook_active)을 읽는다.
    대기 표시(pending.json)가 없는 세션이면 아무것도 하지 않고 0.
    통과하면 결과를 확정(기록 폴더로 복사, output=file이면 out_dir에도)하고 대기 표시를 지운 뒤 0.
    처음 걸리면 stderr에 이유를 쓰고 2(Claude가 고치게 막는다).
    두 번째에도 걸리면 더 막지 않는다. 결과를 확정하지 않고 대기 표시만 지운 뒤 0.
"""
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone

from . import state
from .fetch import session_dir

CATEGORIES = ("new", "changed", "fixed", "deprecating", "other")
COPIED = ("title", "link", "date")
COUNT_KEYS = CATEGORIES
# 숫자 뒤에 (공백 0~1개) 건·개·가지·곳이 오면 '몇 건·몇 개' 표기로 본다. '3개월'은 기간이라 뺀다.
NUMBER_WORD = re.compile(r"\d[\d,]*\s?(?:건|개(?!월)|가지|곳)")
SESSION_RE = re.compile(r"[A-Za-z0-9._-]+")
USAGE = ("사용법: ai-news-check <결과파일> <원본파일>\n"
         "       ai-news-check --session <세션ID>\n"
         "       ai-news-check --hook   (Stop 훅, stdin으로 JSON)")


class CheckError(Exception):
    pass


def _label(src, iid):
    return f"[{src}] {iid}"


def check_result(result, fetched):
    """위반을 한국어 줄 목록으로 돌려준다. 비어 있으면 통과."""
    v = []
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        return ["결과 파일의 모양이 틀렸다: 최상위는 {\"generated_at\": ..., \"items\": [...]} 이어야 한다"]

    expected = {}
    for name, res in (fetched.get("sources") or {}).items():
        if not res.get("ok"):
            continue
        for it in res.get("items") or []:
            expected[(it["source"], it["id"])] = it

    seen = set()
    for n, it in enumerate(result["items"], 1):
        if not isinstance(it, dict):
            v.append(f"{n}번째 항목이 객체가 아니다")
            continue
        key = (it.get("source"), it.get("id"))
        label = _label(*key)
        if key in seen:
            v.append(f"중복 항목: {label} — 한 번만 넣는다")
            continue
        seen.add(key)
        src = expected.get(key)
        if src is None:
            v.append(f"원본에 없는 항목: {label} — 지운다(실패한 소스나 원본에 없는 id는 넣지 않는다)")
            continue
        v.extend(_check_item(it, src, label))

    for key in expected:
        if key not in seen:
            v.append(f"빠진 항목 (원본에는 있음): {_label(*key)} — 보기 파일의 이 항목을 결과에 넣는다")
    return v


def _check_item(it, src, label):
    v = []
    for f in COPIED:
        if it.get(f) != src.get(f):
            v.append(f"{label}: {f}가 원본과 다르다 — 원본 값 {json.dumps(src.get(f), ensure_ascii=False)}을 그대로 쓴다")

    cat = it.get("category")
    if cat not in CATEGORIES:
        v.append(f"{label}: category {json.dumps(cat, ensure_ascii=False)}는 쓸 수 없다 — {', '.join(CATEGORIES)} 중 하나")

    for f in ("headline", "lead"):
        if not isinstance(it.get(f), str) or not it[f].strip():
            v.append(f"{label}: {f}가 비었다")
    if not isinstance(it.get("why"), str):
        v.append(f"{label}: why가 없다 — 문자열로 쓴다(소개문만 있는 소스는 빈 문자열)")
    if "`" in (it.get("headline") or ""):
        v.append(f"{label}: headline에 백틱(`)을 쓰지 않는다")

    if src.get("body_kind") == "intro" and (it.get("why") or "").strip():
        v.append(f"{label}: 소개문만 있는 소식은 why를 빈 문자열로 둔다")

    is_release = "counts" in src
    if is_release:
        counts = src["counts"]
        if it.get("counts") != counts:
            v.append(f"{label}: counts가 원본과 다르거나 없다 — {json.dumps(counts)}를 그대로 쓴다")
        for f in ("headline", "lead", "why"):
            m = NUMBER_WORD.search(it.get(f) or "") if isinstance(it.get(f), str) else None
            if m:
                v.append(f"{label}: {f}에 수 표기 '{m.group(0)}'가 있다 — 릴리스 해설에는 몇 건·몇 개를 쓰지 않고"
                         " 가장 중요한 변화를 이름으로 말한다(수는 counts에만)")
        if cat in CATEGORIES:
            if all(counts.get(k, 0) == 0 for k in COUNT_KEYS):
                if cat != "other":
                    v.append(f"{label}: 센 항목이 모두 0인 릴리스는 category를 other로 한다")
            elif counts.get(cat, 0) == 0:
                v.append(f"{label}: category {cat}의 센 수가 0이다 — counts가 1 이상인 분류 중에서 고른다")
    elif "counts" in it:
        v.append(f"{label}: 뉴스 항목에는 counts를 넣지 않는다")
    return v


def _load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise CheckError(f"{what} 파일이 없다: {path}")
    except (OSError, ValueError) as e:
        raise CheckError(f"{what} 파일을 읽을 수 없다({type(e).__name__}): {path}")


def _check_files(result_path, fetched_path):
    fetched = _load(fetched_path, "원본")
    result = _load(result_path, "결과")
    return check_result(result, fetched)


def _report(violations, result_path):
    print(f"ai-news-check: 결과 파일 검사에 {len(violations)}곳이 걸렸다. {result_path} 를 고친다.", file=sys.stderr)
    for line in violations:
        print(f"- {line}", file=sys.stderr)


def stamp(now):
    return now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def finalize(sdir, pending, now):
    """result.json·fetched.json을 기록 폴더(output=file이면 out_dir에도)에 <시각>.json·<시각>.fetched.json으로 둔다."""
    st = stamp(now)
    targets = [os.path.join(pending["data_dir"], "records")]
    opts = pending.get("options") or {}
    if opts.get("output") == "file" and opts.get("out_dir"):
        targets.append(opts["out_dir"])
    placed = []
    for d in targets:
        os.makedirs(d, exist_ok=True)
        res = os.path.join(d, f"{st}.json")
        fet = os.path.join(d, f"{st}.fetched.json")
        shutil.copyfile(os.path.join(sdir, "fetched.json"), fet + ".tmp")
        os.replace(fet + ".tmp", fet)
        shutil.copyfile(os.path.join(sdir, "result.json"), res + ".tmp")
        os.replace(res + ".tmp", res)
        placed.append((res, fet))
    update_seen(sdir, pending)
    return placed


def update_seen(sdir, pending):
    """확정한 결과의 id를 본 ID 기록에 더한다. 기록이 없던 소스는 그때 목록 전체를 기준선으로 남긴다."""
    fetched = _load(os.path.join(sdir, "fetched.json"), "원본")
    result = _load(os.path.join(sdir, "result.json"), "결과")
    data_dir = pending["data_dir"]
    for name, res in (fetched.get("sources") or {}).items():
        if not res.get("ok"):
            continue
        ids = [i["id"] for i in result.get("items", []) if i.get("source") == name]
        existing = state.load_seen(data_dir, name)
        merged = state.merge_ids(ids, existing, res.get("all_ids") or [])
        if existing is None or merged != existing:
            state.save_seen(data_dir, name, merged)


def _hook():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    session = str(data.get("session_id") or "")
    if not SESSION_RE.fullmatch(session) or session in (".", ".."):
        return 0
    sdir = session_dir(session)
    pending_path = os.path.join(sdir, "pending.json")
    if not os.path.exists(pending_path):
        return 0
    result_path = os.path.join(sdir, "result.json")
    try:
        pending = _load(pending_path, "대기 표시")
        violations = _check_files(result_path, os.path.join(sdir, "fetched.json"))
    except CheckError as e:
        violations = [str(e) + " — 스킬 절차 3대로 result.json을 쓴다"]
        pending = None

    if not violations and pending:
        placed = finalize(sdir, pending, datetime.now(timezone.utc))
        os.remove(pending_path)
        print("ai-news-check: 검사 통과. 결과를 확정했다.")
        for res, fet in placed:
            print(f"- {res}\n- {fet}")
        return 0

    if data.get("stop_hook_active"):
        os.remove(pending_path)
        print("ai-news-check: 두 번째 검사에도 걸려 결과를 확정하지 않고 끝냄. 리포트를 다시 실행한다.", file=sys.stderr)
        for line in violations:
            print(f"- {line}", file=sys.stderr)
        return 0

    _report(violations, result_path)
    return 2


def main(argv):
    try:
        if argv == ["--hook"]:
            return _hook()
        if len(argv) == 2 and argv[0] == "--session":
            if not SESSION_RE.fullmatch(argv[1]) or argv[1] in (".", ".."):
                raise CheckError("--session 값에 쓸 수 없는 글자가 있다")
            sdir = session_dir(argv[1])
            result_path = os.path.join(sdir, "result.json")
            fetched_path = os.path.join(sdir, "fetched.json")
        elif len(argv) == 2 and not argv[0].startswith("--"):
            result_path, fetched_path = argv
        else:
            print(USAGE, file=sys.stderr)
            return 2
        violations = _check_files(result_path, fetched_path)
    except CheckError as e:
        print(f"ai-news-check: {e}", file=sys.stderr)
        return 1
    if violations:
        _report(violations, result_path)
        return 1
    print("검사 통과")
    return 0
