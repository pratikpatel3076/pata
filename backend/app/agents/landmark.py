import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from rapidfuzz import fuzz

from app.models.schemas import Coordinate, LandmarkEvidence, ParsedAddress
from app.services.overpass import OverpassClient, OverpassUnavailable
from app.utils.text import CATEGORY_OVERPASS_FILTERS, significant_tokens

logger = logging.getLogger("pata.landmark")


@dataclass
class LandmarkMeta:
    calls: int = 0
    cache_hits: int = 0
    external_ms: int = 0
    degraded: bool = False
    error: Optional[str] = None


@dataclass
class LandmarkOutcome:
    landmarks: List[LandmarkEvidence] = field(default_factory=list)
    meta: LandmarkMeta = field(default_factory=LandmarkMeta)
    warnings: List[str] = field(default_factory=list)


CATEGORY_WORD_STOP = {
    "temple", "mandir", "masjid", "mosque", "church", "gurudwara", "gurdwara",
    "school", "hospital", "bank", "atm", "market", "station", "stand",
    "restaurant", "hotel", "park", "mall", "cinema", "devalayam", "kovil",
}


class LandmarkAgent:
    def __init__(self, overpass: OverpassClient):
        self.overpass = overpass

    async def find(
        self,
        parsed: ParsedAddress,
        context: Coordinate,
        context_label: str,
        radius_m: int,
        max_results: int = 12,
    ) -> LandmarkOutcome:
        meta = LandmarkMeta()
        landmark_text = parsed.landmark or ""
        if not landmark_text:
            return LandmarkOutcome(meta=meta)

        if not self.overpass.endpoints:
            meta.degraded = True
            meta.error = "OSM disabled"
            return LandmarkOutcome(meta=meta, warnings=["OSM lookup disabled by configuration."])

        name_match_scored = await self._name_query(parsed, context, radius_m, meta, max_results)

        if not name_match_scored and parsed.landmark_category:
            try:
                t0 = time.perf_counter()
                candidates = await self.overpass.category_scan(
                    context.latitude, context.longitude, parsed.landmark_category, radius_m
                )
                meta.external_ms += int((time.perf_counter() - t0) * 1000)
                meta.calls += 1
                for lmv in candidates:
                    lmv.name_match_score = round(
                        fuzz.WRatio(landmark_text.lower(), lmv.name.lower()) / 100.0 * 0.6, 3
                    )
                    lmv.matched_via = f"category:{parsed.landmark_category}"
                scored_pairs = [(s, lmv) for s, lmv in ((l.name_match_score, l) for l in candidates) if s > 0.2]
                for _, lmv in scored_pairs:
                    lmv.name_match_score = round(lmv.name_match_score / 0.6, 3)
                name_match_scored = [lmv for _, lmv in sorted(scored_pairs, key=lambda p: -p[0])][:max_results]
            except OverpassUnavailable as exc:
                meta.external_ms += int((time.perf_counter() - t0) * 1000)
                meta.degraded = True
                meta.error = str(exc)[:200]

        landmarks = dedupe(name_match_scored)
        warnings: List[str] = []
        if not landmarks and not meta.degraded:
            warnings.append(
                f"No OSM feature named '{landmark_text}' found within {radius_m} m of {context_label}."
            )
        elif meta.degraded:
            warnings.append("OSM evidence unavailable; result relies on weaker evidence sources.")
        return LandmarkOutcome(landmarks=landmarks, meta=meta, warnings=warnings)

    async def _name_query(
        self,
        parsed: ParsedAddress,
        context: Coordinate,
        radius_m: int,
        meta: LandmarkMeta,
        max_results: int,
    ) -> List[LandmarkEvidence]:
        landmark_text = parsed.landmark or ""
        phrase = landmark_text.strip()
        tokens = [t for t in significant_tokens(landmark_text)]
        category_filters = CATEGORY_OVERPASS_FILTERS.get(parsed.landmark_category or "")
        attempts = [(phrase, tokens, category_filters), (phrase, tokens, None)]
        stripped_tokens = [t for t in tokens if t.lower() not in CATEGORY_WORD_STOP]
        if stripped_tokens and stripped_tokens != tokens:
            attempts.append((" ".join(stripped_tokens), stripped_tokens, category_filters))
        attempts.append((" ".join(stripped_tokens or tokens), stripped_tokens or tokens, None))

        seen_queries = set()
        best_scored: List[Tuple[float, LandmarkEvidence]] = []
        for q_phrase, q_tokens, filters in attempts:
            key = (q_phrase.lower(), tuple(q_tokens), bool(filters))
            if key in seen_queries:
                continue
            seen_queries.add(key)
            started = time.perf_counter()
            try:
                candidates = await self.overpass.search_named_pois(
                    lat=context.latitude,
                    lon=context.longitude,
                    name_tokens=q_tokens,
                    phrase=q_phrase,
                    radius_m=radius_m,
                    category_filters=filters,
                    max_results=max_results,
                )
                meta.calls += 1
            except OverpassUnavailable as exc:
                meta.degraded = True
                meta.error = str(exc)[:200]
                continue
            finally:
                meta.external_ms += int((time.perf_counter() - started) * 1000)
            scored = [
                (name_match_score(landmark_text, lm.name), lm)
                for lm in candidates
            ]
            scored = [(s, lm) for s, lm in scored if s >= 0.45]
            scored.sort(key=lambda pair: (-pair[0], pair[1].distance_from_context_m or 9e9))
            if scored:
                best_scored = scored[:max_results]
                break
        out = []
        for score, lm in best_scored:
            lm.name_match_score = round(score, 3)
            lm.matched_via = "name"
            out.append(lm)
        return out


def name_match_score(address_landmark: str, osm_name: str) -> float:
    ratio = fuzz.WRatio(address_landmark.lower(), osm_name.lower()) / 100.0
    a_tokens = set(t for t in address_landmark.lower().split() if t not in CATEGORY_WORD_STOP and len(t) >= 3)
    b_tokens = set(t for t in osm_name.lower().split() if len(t) >= 3)
    if a_tokens:
        overlap = len(a_tokens & b_tokens) / len(a_tokens)
        ratio = max(ratio, overlap * 0.9)
    return min(1.0, ratio)


def dedupe(landmarks: List[LandmarkEvidence]) -> List[LandmarkEvidence]:
    out: List[LandmarkEvidence] = []
    for lm in sorted(landmarks, key=lambda x: -(x.name_match_score or 0)):
        dup = False
        for kept in out:
            if kept.id == lm.id:
                dup = True
                break
            if (
                kept.name.lower() == lm.name.lower()
                and abs(kept.latitude - lm.latitude) < 0.0003
                and abs(kept.longitude - lm.longitude) < 0.0003
            ):
                dup = True
                break
        if not dup:
            out.append(lm)
    return out
