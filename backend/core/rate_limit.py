"""In-process sliding-window rate limiter protecting auth, join enumeration, and compute."""

from __future__ import annotations

from collections import deque
import math
import threading
import time

from fastapi import Request, status

from backend.core.config import Settings
from backend.core.errors import AppError

_WINDOW_SECONDS = 60.0
_MAX_BUCKETS = 50_000


class SlidingWindowRateLimiter:
    """Thread-safe in-process sliding window limiter (per-process; use Redis/Cloud Armor at edge)."""

    def __init__(self, max_buckets: int = _MAX_BUCKETS) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._max_buckets = max_buckets

    def _prune(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def _evict_if_full(self, cutoff: float) -> None:
        if len(self._buckets) < self._max_buckets:
            return
        stale_keys = [
            key
            for key, dq in self._buckets.items()
            if not dq or dq[-1] <= cutoff
        ]
        for key in stale_keys:
            del self._buckets[key]
        while len(self._buckets) >= self._max_buckets:
            oldest_key = next(iter(self._buckets))
            del self._buckets[oldest_key]

    def check_only(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: float = _WINDOW_SECONDS,
    ) -> tuple[bool, int]:
        """Inspect whether key is under limit without recording a hit."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if not bucket:
                return True, 0
            self._prune(bucket, cutoff)
            if len(bucket) < limit:
                return True, 0
            retry_after = max(1, math.ceil(window_seconds - (now - bucket[0])))
            return False, retry_after

    def record_and_check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: float = _WINDOW_SECONDS,
    ) -> tuple[bool, int]:
        """Record one hit and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                self._evict_if_full(cutoff)
                bucket = deque()
                self._buckets[key] = bucket
            else:
                self._prune(bucket, cutoff)
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (for isolated tests)."""
        with self._lock:
            self._buckets.clear()


_GLOBAL_LIMITER = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the process-local rate limiter instance."""
    return _GLOBAL_LIMITER


def client_ip_from_request(request: Request) -> str:
    """Return direct peer host without trusting arbitrary client X-Forwarded-For headers."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_rate_limit(
    *,
    settings: Settings,
    key: str,
    limit: int,
    message: str,
    record_hit: bool = True,
    window_seconds: float = _WINDOW_SECONDS,
) -> None:
    """Enforce per-key rate limit when enabled and emit 429 + Retry-After on excess."""
    if not settings.rate_limit_enabled or limit <= 0:
        return
    limiter = get_rate_limiter()
    if record_hit:
        allowed, retry_after = limiter.record_and_check(
            key, limit=limit, window_seconds=window_seconds
        )
    else:
        allowed, retry_after = limiter.check_only(
            key, limit=limit, window_seconds=window_seconds
        )
    if not allowed:
        raise AppError(
            code="RATE_LIMITED",
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
        )
