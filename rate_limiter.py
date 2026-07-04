# ─────────────────────────────────────────────────────────────────────────────
# GLOBAL RATE LIMITER
# ─────────────────────────────────────────────────────────────────────────────
"""
A sliding-window rate limiter: enforces "no more than N acquire() calls in
any trailing 1-second window," shared by every caller holding a reference
to the same instance.

Used by ena_pipeline.py to throttle outbound NCBI Entrez requests to NCBI's
documented rate limit (3/sec without an API key, 10/sec with one), and
reused as-is by the Nucleva web app (nucleva/app/pipeline/fetchers.py) so
concurrent jobs from different users share the exact same limiter object
and can't collectively exceed the limit (PHASE0_BRIEF Task 1, requirement 7).

Correct only within a single running process — it's a plain in-memory
object, so separate OS processes (e.g. ena_pipeline.py's own
ProcessPoolExecutor multi-file mode, or a multi-worker web server
deployment) each get their own independent copy and are NOT coordinated
with each other. That's fine for the web app today since Task 1 Stage 3
assumes a single uvicorn process; extending across processes would need
shared external state (e.g. Redis) instead of this class.
"""
import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    def __init__(self, max_per_second: int):
        self._max = max_per_second
        self._lock = threading.Lock()
        self._timestamps = deque()  # monotonic times of calls in the last second

    def acquire(self) -> None:
        """Blocks until sending one more call would stay within the rate limit."""
        while True:
            with self._lock:
                now = time.monotonic()
                while self._timestamps and now - self._timestamps[0] >= 1.0:
                    self._timestamps.popleft()
                if len(self._timestamps) < self._max:
                    self._timestamps.append(now)
                    return
                wait = 1.0 - (now - self._timestamps[0])
            time.sleep(max(wait, 0.001))
