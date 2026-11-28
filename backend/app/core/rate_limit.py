from collections import defaultdict, deque
from threading import Lock
import time

from app.core.errors import AppError


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by (bucket, identifier)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, bucket: str, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        full_key = f"{bucket}:{key}"
        with self._lock:
            q = self._hits[full_key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                raise AppError(
                    code="RATE_LIMITED",
                    status_code=429,
                    message_en="Too many requests. Please wait a moment and try again.",
                    message_hi="Bahut zyada requests bheji gayi hain. Kripya thodi der baad koshish karein.",
                    message_bn="অনেক বেশি অনুরোধ পাঠানো হয়েছে। অনুগ্রহ করে কিছুক্ষণ পর আবার চেষ্টা করুন।",
                )
            q.append(now)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = InMemoryRateLimiter()
