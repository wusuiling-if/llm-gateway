import time
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class _Window:
    start: float = 0.0
    count: int = 0


class RateLimiter:
    """In-memory sliding window rate limiter per key_id."""

    def __init__(self):
        self._windows: dict[int, _Window] = defaultdict(_Window)

    def check(self, key_id: int, limit_rpm: int) -> bool:
        """Returns True if the request is within the rate limit."""
        if limit_rpm <= 0:
            return True  # no limit

        now = time.monotonic()
        win = self._windows[key_id]

        # 60-second sliding window
        if now - win.start >= 60.0:
            win.start = now
            win.count = 0

        if win.count >= limit_rpm:
            return False

        win.count += 1
        return True

    def cleanup(self) -> None:
        """Remove stale windows (call periodically)."""
        now = time.monotonic()
        stale = [kid for kid, w in self._windows.items() if now - w.start >= 120.0]
        for kid in stale:
            del self._windows[kid]
