"""Bounded concurrency queue and per-key token-bucket rate limiter for Gateway (:8000)."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass


class QueueFullError(RuntimeError):
    """Raised when both inference slots and the bounded waiting queue are full."""


class RateLimitExceededError(RuntimeError):
    """Raised when a client API key exhausts its token bucket."""

    def __init__(self, retry_after_sec: int) -> None:
        super().__init__("Rate limit exceeded.")
        self.retry_after_sec = max(1, retry_after_sec)


class BoundedQueueGate:
    """Bounded `asyncio.Semaphore` + waiting queue that rejects overflow with `QueueFullError`."""

    def __init__(self, max_concurrent: int, max_queue: int) -> None:
        if max_concurrent < 1 or max_queue < 0:
            raise ValueError("max_concurrent must be >= 1 and max_queue >= 0")
        self.max_concurrent = max_concurrent
        self.max_queue = max_queue
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._in_flight = 0
        self._waiting = 0

    @property
    def in_flight(self) -> int:
        return self._in_flight

    @property
    def queued(self) -> int:
        return self._waiting

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[None]:
        if self._in_flight + self._waiting >= self.max_concurrent + self.max_queue:
            raise QueueFullError("Gateway inference queue is full.")
        self._waiting += 1
        try:
            await self._semaphore.acquire()
        except BaseException:
            self._waiting -= 1
            raise
        self._waiting -= 1
        self._in_flight += 1
        try:
            yield
        finally:
            self._in_flight -= 1
            self._semaphore.release()


@dataclass
class _BucketState:
    tokens: float
    last_refill: float


class TokenBucketLimiter:
    """In-memory per-application token-bucket rate limiter."""

    def __init__(self, requests_per_minute: int) -> None:
        if requests_per_minute < 1:
            raise ValueError("requests_per_minute must be >= 1")
        self.capacity = float(requests_per_minute)
        self.refill_per_sec = float(requests_per_minute) / 60.0
        self._buckets: dict[str, _BucketState] = {}

    def consume(self, key_id: str, now: float | None = None) -> None:
        """Consume 1 token for `key_id` or raise `RateLimitExceededError`."""
        current = time.monotonic() if now is None else now
        bucket = self._buckets.get(key_id)
        if bucket is None:
            bucket = _BucketState(tokens=self.capacity, last_refill=current)
            self._buckets[key_id] = bucket
        else:
            elapsed = max(0.0, current - bucket.last_refill)
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_per_sec)
            bucket.last_refill = current

        if bucket.tokens < 1.0:
            needed = 1.0 - bucket.tokens
            retry_after = math.ceil(needed / self.refill_per_sec)
            raise RateLimitExceededError(retry_after_sec=retry_after)

        bucket.tokens -= 1.0
