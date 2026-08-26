from dataclasses import dataclass, field
from typing import Dict, List, Optional

from rapidfuzz import fuzz

from app.models.schemas import CandidateScore, LandmarkEvidence, ParsedAddress
from app.utils.geo import band_score, haversine_m


@dataclass
class Candidate:
    id: str
    label: str
    source: str
    lat: float
    lon: float
    admin_state: Optional[str] = None
    admin_district: Optional[str] = None
    matched_landmark_id: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def distance_to(self, lat: float, lon: float) -> float:
        return haversine_m(self.lat, self.lon, lat, lon)


@dataclass
class ScoringContext:
    parsed: ParsedAddress
    pin_centroid_lat: Optional[float] = None
    pin_centroid_lon: Optional[float] = None
    pin_district: Optional[str] = None
    pin_state: Optional[str] = None
    landmarks: List[LandmarkEvidence] = field(default_factory=list)
    dataset_loaded: bool = True
    weights: Dict[str, float] = field(
        default_factory=lambda: {
            "pincode": 25,
            "locality": 20,
            "city_state": 15,
            "landmark_name": 20,
            "relation_distance": 15,
            "street_text": 5,
        }
    )

    @property
    def best_landmark(self) -> Optional[LandmarkEvidence]:
        if not self.landmarks:
            return None
        return max(self.landmarks, key=lambda lm: lm.name_match_score)


RELATION_BANDS = {
    # (ideal_lo_m, ideal_hi_m, fade_out_m)
    "opposite": (15.0, 150.0, 500.0),
    "in_front": (10.0, 120.0, 400.0),
    "behind": (20.0, 200.0, 600.0),
    "beside": (5.0, 100.0, 300.0),
    "near": (0.0, 400.0, 1200.0),
    "inside": (0.0, 40.0, 150.0),
}

PIN_DISTANCE_TIERS = [
    (1.0, 1.00),
    (2.5, 0.80),
    (5.0, 0.55),
    (8.0, 0.30),
]


def _pin_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    if not parsed_has_pin(ctx.parsed):
        return None
    if cand.source == "pincode":
        if ctx.pin_centroid_lat is None:
            return None
        dist_km = cand.distance_to(ctx.pin_centroid_lat, ctx.pin_centroid_lon) / 1000.0
        for threshold, value in PIN_DISTANCE_TIERS:
            if dist_km <= threshold:
                return value * 0.7
        return 0.0
    if ctx.pin_centroid_lat is None:
        return None
    dist_km = cand.distance_to(ctx.pin_centroid_lat, ctx.pin_centroid_lon) / 1000.0
    for threshold, value in PIN_DISTANCE_TIERS:
        if dist_km <= threshold:
            return value
    return 0.0


def _locality_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    locality = ctx.parsed.locality
    if not locality:
        return None
    score = fuzz.WRatio(locality.lower(), cand.label.lower())
    if cand.admin_district and ctx.pin_district:
        if fuzz.partial_ratio(cand.admin_district.lower(), ctx.pin_district.lower()) >= 85:
            score = min(100.0, score + 5)
    return min(100.0, score) / 100.0


def _city_state_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    checks = 0
    passed = 0
    if ctx.pin_state or ctx.parsed.state:
        expected_state = ctx.pin_state or ctx.parsed.state
        if cand.admin_state:
            checks += 1
            if fuzz.partial_ratio(expected_state.lower(), cand.admin_state.lower()) >= 80:
                passed += 1
        elif cand.admin_district:
            checks += 1
            if fuzz.partial_ratio((ctx.pin_district or "").lower(), cand.admin_district.lower()) >= 80:
                passed += 1
        else:
            return None
    if ctx.parsed.city and cand.admin_district:
        checks += 1
        if fuzz.partial_ratio(ctx.parsed.city.lower(), cand.admin_district.lower()) >= 75:
            passed += 1
    if checks == 0:
        return None
    return passed / checks


def name_similarity(a: str, b: str) -> float:
    ratio = fuzz.WRatio(a.lower(), b.lower()) / 100.0
    tokens_a = set(a.lower().split())
    tokens_b = set(b.lower().split())
    if tokens_a & tokens_b:
        overlap_bonus = len(tokens_a & tokens_b) / max(len(tokens_a), 1) * 0.2
        ratio = min(1.0, ratio + overlap_bonus * 0.25)
    return round(ratio, 3)


def _landmark_name_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    landmark_text = ctx.parsed.landmark
    if not landmark_text:
        return None
    if cand.matched_landmark_id:
        for lm in ctx.landmarks:
            if lm.id == cand.matched_landmark_id:
                return max(0.35, lm.name_match_score)
        return 0.35
    best_lm = ctx.best_landmark
    if best_lm is None:
        return None
    dist = cand.distance_to(best_lm.latitude, best_lm.longitude)
    proximity = band_score(dist, 50.0, 350.0, 900.0)
    return proximity * max(0.4, best_lm.name_match_score)


def _relation_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    relation = ctx.parsed.relation
    landmark_text = ctx.parsed.landmark
    if not relation or not landmark_text:
        return None
    band = RELATION_BANDS.get(relation, RELATION_BANDS["near"])
    anchor: Optional[tuple] = None
    if cand.matched_landmark_id:
        for lm in ctx.landmarks:
            if lm.id == cand.matched_landmark_id:
                anchor = (lm.latitude, lm.longitude)
                break
    else:
        best_lm = ctx.best_landmark
        if best_lm:
            anchor = (best_lm.latitude, best_lm.longitude)
    if anchor is None:
        return None
    dist = cand.distance_to(anchor[0], anchor[1])
    return band_score(dist, band[0], band[1], band[2])


def _street_text_component(cand: Candidate, ctx: ScoringContext) -> Optional[float]:
    street = ctx.parsed.street
    if street:
        return fuzz.WRatio(street.lower(), cand.label.lower()) / 100.0
    house = ctx.parsed.house
    if house and any(ch.isdigit() for ch in house):
        return 0.5 * (fuzz.partial_ratio(house.lower(), cand.label.lower()) / 100.0)
    return None


def parsed_has_pin(parsed: ParsedAddress) -> bool:
    return bool(parsed.pincode)


COMPONENT_FUNCS = {
    "pincode": _pin_component,
    "locality": _locality_component,
    "city_state": _city_state_component,
    "landmark_name": _landmark_name_component,
    "relation_distance": _relation_component,
    "street_text": _street_text_component,
}


class ScoringEngine:
    def __init__(self, weights: Optional[Dict[str, float]] = None):
        if not weights:
            weights = {
                "pincode": 25,
                "locality": 20,
                "city_state": 15,
                "landmark_name": 20,
                "relation_distance": 15,
                "street_text": 5,
            }
        self.weights = {k: v for k, v in weights.items() if v > 0}

    def score(self, cand: Candidate, ctx: ScoringContext) -> CandidateScore:
        components: Dict[str, float] = {}
        available: List[str] = []
        weight_sum = 0.0
        weighted_total = 0.0
        for name, func in COMPONENT_FUNCS.items():
            w = self.weights.get(name, 0.0)
            if w <= 0:
                continue
            raw = func(cand, ctx)
            if raw is None:
                components[name] = -1.0
                continue
            available.append(name)
            components[name] = round(raw, 3)
            weight_sum += w
            weighted_total += w * raw
        final = int(round(weighted_total / weight_sum * 100)) if weight_sum > 0 else 0
        final = max(0, min(99, final))
        anchor_id = cand.matched_landmark_id or (ctx.best_landmark.id if ctx.best_landmark else None)
        distance_m = None
        if anchor_id:
            for lm in ctx.landmarks:
                if lm.id == anchor_id:
                    distance_m = haversine_m(cand.lat, cand.lon, lm.latitude, lm.longitude)
                    break
        return CandidateScore(
            id=cand.id,
            label=cand.label,
            source=cand.source,
            coordinate={"latitude": cand.lat, "longitude": cand.lon},
            score=final,
            components=components,
            available_components=available,
            weights_used={k: self.weights[k] for k in available},
            matched_landmark_id=cand.matched_landmark_id,
            distance_to_landmark_m=distance_m,
            notes=list(cand.notes),
        )
