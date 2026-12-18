"""In-process sliding-window rate limiter protecting auth, join enumeration, and compute."""

from __future__ import annotations

from collections import OrderedDict, deque
import math
import threading
import time

from fastapi import Request, status

from backend.core.config import Settings
from backend.core.errors import AppError

_WINDOW_SECONDS = 60.0
_MAX_BUCKETS = 50_000


class SlidingWindowRateLimiter:
    """Thread-safe LRU-bounded in-process sliding window limiter (per-process; use Redis/Cloud Armor at edge)."""

    def __init__(self, max_buckets: int = _MAX_BUCKETS) -> None:
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._in_flight: dict[str, int] = {}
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
            if (not dq or dq[-1] <= cutoff) and self._in_flight.get(key, 0) == 0
        ]
        for key in stale_keys:
            del self._buckets[key]
        if len(self._buckets) < self._max_buckets:
            return
        # Prioritize evicting low-hit single-probe buckets before actively throttled buckets.
        low_hit_keys = [
            key
            for key, dq in self._buckets.items()
            if len(dq) <= 1 and self._in_flight.get(key, 0) == 0
        ]
        for key in low_hit_keys:
            del self._buckets[key]
            if len(self._buckets) < self._max_buckets:
                return
        while len(self._buckets) >= self._max_buckets:
            candidates = (
                (len(dq), key)
                for key, dq in self._buckets.items()
                if self._in_flight.get(key, 0) == 0
            )
            victim = min(candidates, default=None)
            if victim is None:
                break
            del self._buckets[victim[1]]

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
            pending = self._in_flight.get(key, 0)
            if not bucket:
                if pending >= limit:
                    return False, max(1, math.ceil(window_seconds))
                return True, 0
            self._buckets.move_to_end(key)
            self._prune(bucket, cutoff)
            if len(bucket) + pending < limit:
                return True, 0
            retry_after = (
                max(1, math.ceil(window_seconds - (now - bucket[0])))
                if bucket
                else max(1, math.ceil(window_seconds))
            )
            return False, retry_after

    def acquire_in_flight(
        self,
        guards: tuple[tuple[str, int], ...],
        *,
        window_seconds: float = _WINDOW_SECONDS,
    ) -> tuple[bool, int]:
        """Atomically check all keys against (len(bucket) + in_flight) < limit and reserve slots."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            for key, limit in guards:
                if limit <= 0:
                    continue
                bucket = self._buckets.get(key)
                pending = self._in_flight.get(key, 0)
                if bucket is not None:
                    self._buckets.move_to_end(key)
                    self._prune(bucket, cutoff)
                    used = len(bucket) + pending
                else:
                    used = pending
                if used >= limit:
                    retry_after = (
                        max(1, math.ceil(window_seconds - (now - bucket[0])))
                        if bucket
                        else 1
                    )
                    return False, retry_after
            for key, limit in guards:
                if limit <= 0:
                    continue
                self._in_flight[key] = self._in_flight.get(key, 0) + 1
            return True, 0

    def release_in_flight(
        self,
        guards: tuple[tuple[str, int], ...],
        *,
        record_failure: bool,
        window_seconds: float = _WINDOW_SECONDS,
    ) -> tuple[bool, int]:
        """Release reserved slots and optionally record failure hits atomically."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            max_retry = 0
            blocked = False
            for key, limit in guards:
                if limit <= 0:
                    continue
                cur = self._in_flight.get(key, 0)
                if cur <= 1:
                    self._in_flight.pop(key, None)
                else:
                    self._in_flight[key] = cur - 1

                if not record_failure:
                    continue
                bucket = self._buckets.get(key)
                if bucket is None:
                    self._evict_if_full(cutoff)
                    if len(self._buckets) >= self._max_buckets:
                        blocked = True
                        max_retry = max(max_retry, 1)
                        continue
                    bucket = deque()
                    self._buckets[key] = bucket
                else:
                    self._buckets.move_to_end(key)
                    self._prune(bucket, cutoff)
                if len(bucket) >= limit:
                    blocked = True
                    max_retry = max(
                        max_retry,
                        max(1, math.ceil(window_seconds - (now - bucket[0]))),
                    )
                else:
                    bucket.append(now)
            return (not blocked), max_retry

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
                if len(self._buckets) >= self._max_buckets:
                    return False, 1
                bucket = deque()
                self._buckets[key] = bucket
            else:
                self._buckets.move_to_end(key)
                self._prune(bucket, cutoff)
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def bucket_count(self) -> int:
        """Return current number of tracked buckets (for observability/tests)."""
        with self._lock:
            return len(self._buckets)

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets and in-flight slots."""
        with self._lock:
            self._buckets.clear()
            self._in_flight.clear()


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
