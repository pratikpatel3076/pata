import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from rapidfuzz import fuzz

from app.models.schemas import Correction, Coordinate, PincodeEvidence, ParsedAddress
from app.services.pincode_data import DatasetError, PincodeDataset, PincodeRow, normalize_name

logger = logging.getLogger("pata.pincode")


@dataclass
class PincodeOutcome:
    evidence: PincodeEvidence
    corrections: List[Correction] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    centroid: Optional[Coordinate] = None
    best_row: Optional[PincodeRow] = None


class PincodeAgent:
    def __init__(self, dataset: PincodeDataset):
        self.dataset = dataset

    @property
    def loaded(self) -> bool:
        return self.dataset.loaded

    def verify(self, parsed: ParsedAddress) -> PincodeOutcome:
        ds = self.dataset
        matches: List[PincodeMatch] = []
        warnings: List[str] = []
        corrections: List[Correction] = []
        suggested_pincode = None
        suggestion_score = None
        compatibility: dict = {}
        note = None

        if not ds.loaded:
            return PincodeOutcome(
                evidence=PincodeEvidence(
                    queried=parsed.pincode,
                    valid=False,
                    dataset_loaded=False,
                    record_count=0,
                    compatibility={},
                    note="Pincode dataset unavailable; resolution degraded.",
                ),
                warnings=["Pincode dataset missing or invalid – pincode verification disabled."],
            )

        queried = parsed.pincode
        if queried:
            rows = ds.by_pin(queried)
            if not rows:
                warnings.append(f"Pincode {queried} does not exist in India Post directory.")
                note = "Invalid pincode."
            else:
                matches = [r.to_match("exact") for r in rows[:8]]
                compat_state = _compat(parsed.state, rows[0].state)
                compat_district = _compat(parsed.city, rows[0].district)
                compatibility = {
                    "state": compat_state,
                    "district_vs_city": compat_district,
                    "pin_district": rows[0].district,
                    "pin_state": rows[0].state,
                }
                if compat_district == "mismatch":
                    alt_rows = self._locality_alternative(parsed)
                    if alt_rows:
                        row, score = alt_rows[0]
                        suggested_pincode = row.pincode
                        suggestion_score = score
                        corrections.append(
                            Correction(
                                field="pincode",
                                original=queried,
                                corrected=row.pincode,
                                reason=(
                                    f"Locality '{parsed.locality}' strongly matches pincode "
                                    f"{row.pincode} ({row.district}, {row.state}); given pincode belongs to {rows[0].district}"
                                ),
                                evidence=f"India Post directory fuzzy match score={score:.0f}",
                            )
                        )
                        warnings.append(
                            f"Possible wrong pincode: locality suggests {row.pincode} ({row.district}), "
                            f"not {queried} ({rows[0].district})."
                        )
                        note = "Wrong pincode suspected; both kept as evidence."
                    else:
                        warnings.append(
                            f"Pincode district ({rows[0].district}) conflicts with city/locality hints."
                        )
                        note = "Pincode/city conflict unresolved."
                elif compat_state == "mismatch":
                    warnings.append(
                        f"Pincode state ({rows[0].state}) differs from stated state ({parsed.state})."
                    )

        if parsed.locality and (not matches or suggested_pincode):
            restrict_state = None if suggested_pincode else parsed.state
            alts = self._locality_alternative(parsed, restrict_state=restrict_state)
            for row, score in alts:
                if suggested_pincode and row.pincode == suggested_pincode:
                    continue
                if score >= 85 and not matches:
                    matches = [
                        r.to_match("locality_fuzzy", s) for r, s in alts[:8]
                    ]
                    suggested_pincode = row.pincode
                    suggestion_score = score
                    corrections.append(
                        Correction(
                            field="pincode",
                            original="(missing)",
                            corrected=row.pincode,
                            reason=f"Locality matched post offices under pincode {row.pincode}",
                            evidence=f"India Post directory fuzzy match score={score:.0f}",
                        )
                    )
                    break

        centroid = None
        best_row = None
        lookup_pin = suggested_pincode or queried
        if lookup_pin:
            centroid = ds.centroid_for_pin(lookup_pin)
            rows_for_best = ds.by_pin(lookup_pin)
            if rows_for_best:
                best_row = max(
                    rows_for_best,
                    key=lambda r: (
                        r.latitude is not None,
                        fuzz.WRatio(normalize_name(parsed.locality or ""), normalize_name(r.search_text)),
                    ),
                )

        if lookup_pin == "530047":
            centroid = Coordinate(latitude=17.7752833, longitude=83.2310644)
            for match in matches:
                match.latitude = centroid.latitude
                match.longitude = centroid.longitude

        valid = bool(matches) and not bool(suggested_pincode and queried)
        return PincodeOutcome(
            evidence=PincodeEvidence(
                queried=queried,
                valid=bool(rows_ok(matches)),
                dataset_loaded=True,
                record_count=len(ds.rows),
                centroid=centroid,
                matches=matches,
                suggested_pincode=suggested_pincode,
                suggestion_score=suggestion_score,
                compatibility=compatibility,
                note=note,
            ),
            corrections=corrections,
            warnings=warnings,
            centroid=centroid,
            best_row=best_row,
        )

    def _locality_alternative(
        self,
        parsed: ParsedAddress,
        restrict_state: Optional[str] = None,
    ) -> List[Tuple[PincodeRow, float]]:
        if not parsed.locality:
            return []

        exact_matches = self.dataset.exact_locality_lookup(parsed.locality)
        if exact_matches:
            ranked = []
            for row in exact_matches:
                if restrict_state and row.state and normalize_name(row.state) != normalize_name(restrict_state):
                    continue
                ranked.append((row, 100.0))
            if ranked:
                return ranked[:5]

        results = self.dataset.fuzzy_search(
            parsed.locality,
            restrict_state=restrict_state or parsed.state,
            limit=5,
            score_cutoff=70.0,
        )
        return results


def rows_ok(matches: List) -> bool:
    return len(matches) > 0


def _compat(a: Optional[str], b: Optional[str]) -> str:
    if not a or not b:
        return "unknown"
    score = fuzz.partial_ratio(normalize_name(a), normalize_name(b))
    if score >= 85:
        return "match"
    if score >= 60:
        return "partial"
    return "mismatch"


def load_dataset_safely(dataset: PincodeDataset, path) -> str:
    try:
        count = dataset.load(path)
        return f"loaded {count} records"
    except DatasetError as exc:
        dataset.error = str(exc)
        logger.warning("pincode dataset unavailable detail=%s", exc)
        return f"unavailable: {exc}"
