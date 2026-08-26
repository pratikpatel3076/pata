import asyncio
import logging
import time
from typing import Dict, List, Optional

import httpx

from app.models.schemas import LandmarkEvidence
from app.services.cache import RateLimiter, TTLCache
from app.utils.geo import haversine_m
from app.utils.text import (
    CATEGORY_OVERPASS_FILTERS,
    OVERPASS_NAME_KEYS,
    escape_regex,
    sanitize_overpass_fragment,
)

logger = logging.getLogger("pata.overpass")


class OverpassUnavailable(Exception):
    pass


class OverpassClient:
    def __init__(
        self,
        endpoints: List[str],
        timeout_s: float = 8.0,
        retries: int = 1,
        min_interval_s: float = 1.0,
        cache_ttl_s: int = 1800,
        cache_max_items: int = 2048,
        breaker_cooldown_s: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        self.endpoints = [e for e in endpoints if e]
        self.timeout_s = timeout_s
        self.retries = retries
        self.limiter = RateLimiter(min_interval_s)
        self.cache = TTLCache(ttl_s=cache_ttl_s, max_items=cache_max_items)
        self.calls = 0
        self.cache_hits = 0
        self.errors = 0
        self.last_error: Optional[str] = None
        self.breaker_cooldown_s = breaker_cooldown_s
        self._breaker_open_until = 0.0
        self._http = http_client or httpx.AsyncClient(
            headers={"User-Agent": "PATA/0.1 (Indian address resolver demo)"}
        )

    @property
    def cache_stats(self) -> Dict[str, int]:
        s = self.cache.stats()
        return {"hits": s["hits"], "misses": s["misses"], "items": s["items"], "hit_rate": s["hit_rate"]}

    async def close(self) -> None:
        await self._http.aclose()

    async def _request_once(self, endpoint: str, qql: str):
        await self.limiter.wait()
        started = time.perf_counter()
        resp = await self._http.post(endpoint, data={"data": qql}, timeout=self.timeout_s)
        if resp.status_code in (400, 405, 406, 414):
            from urllib.parse import quote

            get_url = f"{endpoint}?data={quote(qql, safe='')}"
            resp = await self._http.get(get_url, timeout=self.timeout_s)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        logger.info("overpass call endpoint=%s status=%s ms=%s", endpoint, resp.status_code, elapsed_ms)
        return resp

    async def query(self, qql: str) -> List[dict]:
        cached = await self.cache.get(qql)
        if cached is not None:
            self.cache_hits += 1
            return cached
        if time.monotonic() < self._breaker_open_until:
            raise OverpassUnavailable("overpass circuit breaker open after repeated failures")
        errors: List[str] = []
        attempts = self.retries + 1
        for attempt in range(attempts):
            endpoint = self.endpoints[attempt % len(self.endpoints)]
            try:
                resp = await self._request_once(endpoint, qql)
                if resp.status_code in (429, 502, 503, 504):
                    raise OverpassUnavailable(f"overpass busy ({resp.status_code})")
                resp.raise_for_status()
                data = resp.json()
                elements = data.get("elements", [])
                await self.cache.set(qql, elements)
                self.calls += 1
                return elements
            except Exception as exc:
                self.errors += 1
                msg = f"{type(exc).__name__}: {exc}"
                errors.append(msg)
                self.last_error = msg[:200]
                if attempt < attempts - 1:
                    backoff = min(2.0, 0.5 * (2**attempt))
                    await asyncio.sleep(backoff)
        logger.warning("overpass unavailable after retries last_error=%s", errors[-1:])
        self._breaker_open_until = time.monotonic() + self.breaker_cooldown_s
        raise OverpassUnavailable("; ".join(errors[-1:]))

    async def search_named_pois(
        self,
        lat: float,
        lon: float,
        name_tokens: List[str],
        phrase: str,
        radius_m: int,
        category_filters: Optional[List[str]] = None,
        max_results: int = 25,
    ) -> List[LandmarkEvidence]:
        selectors: List[str] = []
        safe_phrase = sanitize_overpass_fragment(phrase)
        regex_parts: List[str] = []
        if safe_phrase:
            regex_parts.append(escape_regex(safe_phrase))
        for tok in name_tokens[:3]:
            safe_tok = sanitize_overpass_fragment(tok)
            if len(safe_tok) >= 3 and safe_tok.lower() != safe_phrase.lower():
                regex_parts.append(escape_regex(safe_tok))
        if not regex_parts:
            return []
        regex = "^(" + "|".join(regex_parts) + ")"
        name_clauses = "".join(
            f'[{key}~"{regex}",i]' for key in OVERPASS_NAME_KEYS
        )
        if category_filters:
            for cat_filter in category_filters:
                selectors.append(f'node{cat_filter}{name_clauses}(around:{radius_m},{lat},{lon});')
                selectors.append(f'way{cat_filter}{name_clauses}(around:{radius_m},{lat},{lon});')
        else:
            generic_filters = [
                '["amenity"]',
                '["shop"]',
                '["leisure"~"^(park|garden)$"]',
                '["tourism"~"^(attraction|hotel|museum)$"]',
                '["railway"~"^(station|halt)$"]',
                '["highway"="bus_stop"]',
            ]
            for g in generic_filters:
                selectors.append(f'node{g}{name_clauses}(around:{radius_m},{lat},{lon});')
                selectors.append(f'way{g}{name_clauses}(around:{radius_m},{lat},{lon});')
        body = "\n".join(selectors)
        qql = (
            "[out:json][timeout:%d];\n(\n%s\n);\nout center %d;"
            % (int(max(self.timeout_s - 2, 4)), body, max_results)
        )
        elements = await self.query(qql)
        return parse_elements(elements)

    async def category_scan(
        self,
        lat: float,
        lon: float,
        category: str,
        radius_m: int,
        max_results: int = 30,
    ) -> List[LandmarkEvidence]:
        filters = CATEGORY_OVERPASS_FILTERS.get(category)
        if not filters:
            return []
        selectors = []
        for cat_filter in filters:
            selectors.append(f'node{cat_filter}["name"](around:{radius_m},{lat},{lon});')
            selectors.append(f'way{cat_filter}["name"](around:{radius_m},{lat},{lon});')
        body = "\n".join(selectors)
        qql = (
            "[out:json][timeout:%d];\n(\n%s\n);\nout center %d;"
            % (int(max(self.timeout_s - 2, 4)), body, max_results)
        )
        elements = await self.query(qql)
        return parse_elements(elements)


def element_center(el: dict) -> Optional[tuple]:
    if el.get("type") == "node" and "lat" in el:
        return (el["lat"], el["lon"])
    c = el.get("center") or {}
    if "lat" in c and "lon" in c:
        return (c["lat"], c["lon"])
    return None


def classify_category(tags: Dict[str, str]) -> Optional[str]:
    amenity = tags.get("amenity", "")
    shop = tags.get("shop", "")
    railway = tags.get("railway", "")
    highway = tags.get("highway", "")
    leisure = tags.get("leisure", "")
    religion = tags.get("religion", "")
    if amenity == "place_of_worship":
        return {"muslim": "mosque", "christian": "church", "hindu": "temple", "sikh": "gurudwara"}.get(religion, "place_of_worship")
    if railway in ("station", "halt"):
        return "railway_station"
    if highway == "bus_stop" or amenity == "bus_station":
        return "bus_stop"
    if amenity == "marketplace":
        return "market"
    if amenity in ("school", "college", "university", "kindergarten"):
        return "school"
    if amenity in ("hospital", "clinic", "doctors"):
        return "hospital"
    if amenity == "bank":
        return "bank"
    if amenity == "atm":
        return "atm"
    if amenity in ("restaurant", "fast_food", "food_court"):
        return "restaurant"
    if amenity == "cinema":
        return "cinema"
    if amenity == "police":
        return "police"
    if amenity == "post_office":
        return "post_office"
    if amenity == "pharmacy" or shop == "chemist":
        return "pharmacy"
    if shop == "mall":
        return "mall"
    if leisure in ("park", "garden"):
        return "park"
    return amenity or shop or leisure or railway or highway or None


def display_name(tags: Dict[str, str]) -> str:
    for key in OVERPASS_NAME_KEYS:
        val = tags.get(key)
        if val:
            return val
    return "(unnamed)"


def parse_elements(elements: List[dict], context_lat: Optional[float] = None, context_lon: Optional[float] = None) -> List[LandmarkEvidence]:
    out: List[LandmarkEvidence] = []
    seen_ids = set()
    for el in elements:
        el_id = f'{el.get("type", "?")}/{el.get("id", "?")}'
        if el_id in seen_ids:
            continue
        seen_ids.add(el_id)
        center = element_center(el)
        if not center:
            continue
        tags = {k: str(v) for k, v in (el.get("tags") or {}).items()}
        name = display_name(tags)
        distance = None
        if context_lat is not None and context_lon is not None:
            distance = haversine_m(context_lat, context_lon, center[0], center[1])
        out.append(
            LandmarkEvidence(
                id=el_id,
                name=name,
                category=classify_category(tags),
                latitude=round(center[0], 6),
                longitude=round(center[1], 6),
                distance_from_context_m=distance,
                matched_via="tags",
                tags=tags,
            )
        )
    out.sort(key=lambda lm: (lm.distance_from_context_m or 9e9))
    return out
