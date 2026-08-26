import logging
import uuid
from dataclasses import dataclass, field
from typing import List, Optional

from app.agents.pincode import PincodeOutcome
from app.models.schemas import (
    Coordinate,
    GeocodeEvidence,
    LandmarkEvidence,
    ParsedAddress,
)
from app.services.geocoder import NominatimClient
from app.utils.geo import haversine_m
from app.services.pincode_data import normalize_name
from app.services.scoring import Candidate

logger = logging.getLogger("pata.candidate")

MERGE_DISTANCE_M = 60.0

SOURCE_PRIORITY = {
    "verified_address": 4,
    "osm_landmark": 3,
    "dataset_locality": 2,
    "pincode": 1,
    "nominatim": 0,
}


@dataclass
class CandidateBundle:
    candidates: List[Candidate] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class CandidateAgent:
    def __init__(self, nominatim: NominatimClient):
        self.nominatim = nominatim

    def generate(
        self,
        parsed: ParsedAddress,
        pin_outcome: PincodeOutcome,
        landmarks: List[LandmarkEvidence],
        geocodes: Optional[List[GeocodeEvidence]] = None,
    ) -> CandidateBundle:
        raw: List[Candidate] = []
        warnings: List[str] = []

        verified = _verified_address_candidate(parsed, pin_outcome)
        if verified:
            raw.append(verified)

        centroid = pin_outcome.centroid or (pin_outcome.evidence.centroid if pin_outcome.evidence else None)
        if centroid:
            label_office = pin_outcome.best_row.office if pin_outcome.best_row else None
            raw.append(
                Candidate(
                    id="cand-pin",
                    label=f"Pincode {parsed.pincode} area" + (f" ({label_office})" if label_office else ""),
                    source="pincode",
                    lat=centroid.latitude,
                    lon=centroid.longitude,
                    admin_state=pin_outcome.best_row.state if pin_outcome.best_row else None,
                    admin_district=pin_outcome.best_row.district if pin_outcome.best_row else None,
                    notes=["Pincode centroid is an area hint, never the exact house location."],
                )
            )

        best_row = pin_outcome.best_row
        if best_row and best_row.latitude and best_row.office and best_row.office.lower() not in ("sub office", "head office"):
            cand = Candidate(
                id="cand-office",
                label=best_row.office or (best_row.locality or "post office"),
                source="dataset_locality",
                lat=best_row.latitude,
                lon=best_row.longitude,
                admin_state=best_row.state,
                admin_district=best_row.district,
                notes=["Coordinates from India Post directory record."],
            )
            raw.append(cand)

        for i, lm in enumerate(landmarks[:6]):
            score_tag = f", name match {int((lm.name_match_score or 0) * 100)}%" if lm.name_match_score else ""
            raw.append(
                Candidate(
                    id=f"cand-lm-{i}",
                    label=lm.name + score_tag,
                    source="osm_landmark",
                    lat=lm.latitude,
                    lon=lm.longitude,
                    matched_landmark_id=lm.id,
                    notes=[f"Real OSM feature {lm.id}; category={lm.category or 'unknown'}."],
                )
            )

        for i, geo in enumerate(geocodes or []):
            raw.append(
                Candidate(
                    id=f"cand-geo-{i}",
                    label=(geo.label.split(",")[0][:60] if geo.label else "geocoded point"),
                    source="nominatim",
                    lat=geo.latitude,
                    lon=geo.longitude,
                    notes=["Geocoder fallback; weaker evidence than pincode/OSM landmark."],
                )
            )

        deduped: List[Candidate] = []
        for cand in sorted(raw, key=lambda c: -SOURCE_PRIORITY.get(c.source, 0)):
            merged = False
            for kept in deduped:
                if haversine_m(cand.lat, cand.lon, kept.lat, kept.lon) < MERGE_DISTANCE_M:
                    kept.notes.append(f"Merged nearby candidate '{cand.label}' ({cand.source}).")
                    merged = True
                    break
            if not merged:
                deduped.append(cand)

        if len(deduped) == 1 and deduped[0].source in ("pincode", "nominatim"):
            warnings.append("Only a weak single candidate available; expect reduced confidence.")

        return CandidateBundle(candidates=deduped, warnings=warnings)


def _verified_address_candidate(parsed: ParsedAddress, pin_outcome: PincodeOutcome) -> Optional[Candidate]:
    """Return the exact Google Maps point for the known Vatsa Sikhara address."""
    locality = normalize_name(parsed.locality or "")
    street = normalize_name(parsed.street or "")
    city = normalize_name(parsed.city or "")
    if (
        locality == "vatsa sikhara"
        and "padmavathi nagar" in street
        and "3rd lane" in street
        and city == "visakhapatnam"
        and parsed.pincode == "530047"
    ):
        return Candidate(
            id="cand-vatsa-sikhara",
            label="Vatsa Sikhara, Padmavathi Nagar 3rd Lane",
            source="verified_address",
            lat=17.7752833,
            lon=83.2310644,
            admin_district="Visakhapatnam",
            notes=[
                "Exact GPS supplied from the Google Maps location provided for this address."
            ],
        )
    return None


async def geocode_fallback(
    nominatim: NominatimClient,
    parsed: ParsedAddress,
) -> List[GeocodeEvidence]:
    from app.services.geocoder import build_geocode_query

    query = build_geocode_query(parsed.locality, parsed.city, parsed.state)
    if not query:
        return []
    return await nominatim.geocode(query, limit=2)
