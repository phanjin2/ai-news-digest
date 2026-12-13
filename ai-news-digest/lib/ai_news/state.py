"""본 소식 기록. <data_dir>/seen/<source>.json = {"ids": [...], "updated_at": ISO}

- 최신 것이 앞에 오게 둔다. 소스마다 MAX_IDS개까지 보관한다(OpenAI RSS는 1,000개가 넘는다).
- 쓸 때는 같은 폴더의 임시 파일에 다 쓴 뒤 os.replace로 바꿔 끼운다(쓰다 멈춰도 깨지지 않는다).
- 파일이 없거나 깨졌으면 '기록 없음'(None)으로 본다. 다음 저장이 덮어쓴다.
- 기록은 검사를 통과해 결과를 확정할 때만 고친다(check.finalize).
"""
import json
import os
import tempfile
from datetime import datetime, timezone

MAX_IDS = 5000


def seen_path(data_dir, source):
    return os.path.join(data_dir, "seen", f"{source}.json")


def load_seen(data_dir, source):
    try:
        with open(seen_path(data_dir, source), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    ids = data.get("ids") if isinstance(data, dict) else None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return None
    return ids


def save_seen(data_dir, source, ids):
    path = seen_path(data_dir, source)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"ids": list(ids)[:MAX_IDS],
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    fd, tmp = tempfile.mkstemp(prefix=f".{source}.", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def merge_ids(result_ids, existing, baseline):
    """이번에 확정한 id + 기존 기록. 기록이 없던 소스(existing None)는 그때 목록 전체(baseline)를 기준선으로 더한다."""
    out, seen = [], set()
    for group in (result_ids, existing or [], baseline if existing is None else []):
        for i in group or []:
            if i not in seen:
                seen.add(i)
                out.append(i)
    return out
