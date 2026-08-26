import logging
import re
from typing import Dict, List, Optional

import httpx

from app.models.schemas import GeocodeEvidence
from app.services.cache import RateLimiter, TTLCache

logger = logging.getLogger("pata.geocoder")


class NominatimClient:
    def __init__(
        self,
        url: str,
        timeout_s: float = 6.0,
        min_interval_s: float = 1.1,
        cache_ttl_s: int = 86400,
        contact_email: str = "pata-demo@example.com",
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        self.url = url
        self.timeout_s = timeout_s
        self.limiter = RateLimiter(min_interval_s)
        self.cache = TTLCache(ttl_s=cache_ttl_s)
        self.calls = 0
        self.errors = 0
        self._http = http_client or httpx.AsyncClient(
            headers={"User-Agent": f"PATA/0.1 (address resolver; {contact_email})"}
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def geocode(self, query: str, limit: int = 3) -> List[GeocodeEvidence]:
        key = TTLCache.make_key("nominatim", query.lower(), limit)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        safe_query = re.sub(r"[^\w\s,\-]", " ", query)[:200]
        try:
            await self.limiter.wait()
            resp = await self._http.get(
                self.url,
                params={
                    "q": safe_query,
                    "format": "jsonv2",
                    "limit": limit,
                    "countrycodes": "in",
                    "addressdetails": 1,
                },
                timeout=self.timeout_s,
            )
            resp.raise_for_status()
        except Exception as exc:
            self.errors += 1
            logger.warning("nominatim failure reason=%s", type(exc).__name__)
            return []
        self.calls += 1
        out: List[GeocodeEvidence] = []
        for item in resp.json():
            try:
                out.append(
                    GeocodeEvidence(
                        label=item.get("display_name", "?")[:120],
                        latitude=float(item["lat"]),
                        longitude=float(item["lon"]),
                        importance=item.get("importance"),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        await self.cache.set(key, out)
        return out


def build_geocode_query(locality: Optional[str], city: Optional[str], state: Optional[str]) -> Optional[str]:
    parts = [p.strip() for p in [locality, city, state] if p]
    if not parts:
        return None
    return ", ".join(parts)


def pick_best(results: List[GeocodeEvidence], hint_city: Optional[str] = None) -> Optional[GeocodeEvidence]:
    if not results:
        return None
    if hint_city:
        low_hint = hint_city.lower()
        for r in results:
            if low_hint in r.label.lower():
                return r
    return results[0]


def admin_from_result(result: GeocodeEvidence) -> Dict[str, str]:
    return {"label": result.label}
