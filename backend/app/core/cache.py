"""Bounded in-process TTL cache for read-heavy, rarely-mutated catalog and ruleset data.

Cache entries store only plain data / immutable DTOs / dataclasses (never SQLAlchemy ORM
instances) so cached objects are completely decoupled from database sessions.

Disabled by default in development/test (CATALOG_CACHE_TTL_SEC=0) and enabled in
production (default 60 seconds), with explicit invalidation on every catalog or ruleset
write.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any

from app.core.config import get_settings


class TTLCache:
    """Simple bounded LRU/TTL cache safe for single-thread asyncio event loops."""

    def __init__(self, max_entries: int = 128) -> None:
        self.max_entries = max_entries
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        expires_at = time.monotonic() + ttl_seconds
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = (expires_at, value)
        while len(self._store) > self.max_entries:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


catalog_cache = TTLCache(max_entries=128)


def get_catalog_cache_ttl() -> int:
    """Return effective catalog cache TTL in seconds (0 disables caching)."""
    return get_settings().catalog_cache_ttl_sec


def invalidate_catalog_cache() -> None:
    """Clear all cached catalog, stats, and diagnosis engine ruleset entries."""
    catalog_cache.clear()
