import asyncio
import hashlib
import json
import logging
import random
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("pata.cache")


class TTLCache:
    def __init__(self, ttl_s: int = 1800, max_items: int = 4096, disk_path: Optional[Path] = None):
        self.ttl_s = ttl_s
        self.max_items = max_items
        self.disk_path = disk_path
        self._data: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._lock = asyncio.Lock()
        self._hits = 0
        self._misses = 0
        if disk_path and disk_path.exists():
            self._load_disk()

    @staticmethod
    def make_key(*parts) -> str:
        joined = "\x1f".join(str(p) for p in parts)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:32]

    def _load_disk(self) -> None:
        try:
            raw = json.loads(self.disk_path.read_text(encoding="utf-8"))
            now = time.time()
            for k, (ts, value) in raw.items():
                if now - ts <= self.ttl_s:
                    self._data[k] = (ts, value)
            logger.info("cache loaded from disk items=%s", len(self._data))
        except Exception as exc:
            logger.warning("cache disk load failed reason=%s", type(exc).__name__)

    def save_disk(self) -> None:
        if not self.disk_path or not self._data:
            return
        try:
            payload = {k: v for k, v in list(self._data.items())[-self.max_items:]}
            self.disk_path.parent.mkdir(parents=True, exist_ok=True)
            self.disk_path.write_text(json.dumps(payload), encoding="utf-8")
        except Exception as exc:
            logger.warning("cache disk save failed reason=%s", type(exc).__name__)

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            item = self._data.get(key)
            if item is None:
                self._misses += 1
                return None
            ts, value = item
            if time.time() - ts > self.ttl_s:
                del self._data[key]
                self._misses += 1
                return None
            self._data.move_to_end(key)
            self._hits += 1
            return value

    async def set(self, key: str, value: Any) -> None:
        async with self._lock:
            self._data[key] = (time.time(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def stats(self) -> Dict[str, Any]:
        total = self._hits + self._misses
        return {
            "items": len(self._data),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(self._hits / total, 3) if total else 0.0,
            "ttl_s": self.ttl_s,
        }


class RateLimiter:
    def __init__(self, min_interval_s: float):
        self.min_interval_s = min_interval_s
        self._lock = asyncio.Lock()
        self._next_slot = 0.0

    async def wait(self) -> None:
        if self.min_interval_s <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            delay = self._next_slot - now
            if delay > 0:
                await asyncio.sleep(delay)
            jitter = random.uniform(0, 0.15 * self.min_interval_s)
            self._next_slot = time.monotonic() + self.min_interval_s + jitter
