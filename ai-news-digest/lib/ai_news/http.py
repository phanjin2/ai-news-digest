"""HTTP 받기. 모든 요청에 User-Agent ai-news-digest/0.1, 일시적 오류만 짧게 재시도."""
import socket
import time
import urllib.error
import urllib.request

from . import USER_AGENT

_sleep = time.sleep  # 테스트에서 바꿔 끼운다


class FetchError(Exception):
    """받기 실패. 메시지는 한국어, 비밀 값을 담지 않는다."""


class RateLimited(FetchError):
    """GitHub API 한도. 기다려 다시 보내지 않는다."""


def _is_rate_limit(err):
    if err.code == 429:
        return True
    if err.code == 403:
        remaining = err.headers.get("x-ratelimit-remaining") if err.headers else None
        return remaining == "0"
    return False


def get(url, *, timeout=30, retries=2):
    """url의 내용을 bytes로 돌려준다. 실패하면 FetchError(또는 RateLimited)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if _is_rate_limit(e):
                raise RateLimited(f"GitHub API 한도에 걸려 건너뜀 (HTTP {e.code})") from None
            if e.code < 500:
                raise FetchError(f"HTTP {e.code}: {url}") from None
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, socket.timeout, ConnectionError) as e:
            last = type(e).__name__
        if attempt < retries:
            _sleep(1 + attempt)
    raise FetchError(f"{retries + 1}번 시도했지만 받지 못함 ({last}): {url}")
