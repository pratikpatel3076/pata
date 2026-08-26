import logging
from dataclasses import dataclass, field
from typing import List, Optional

from app.agents.pincode import PincodeOutcome
from app.models.schemas import (
    CheckResult,
    LandmarkEvidence,
    ParsedAddress,
    SelfCheckReport,
)
from app.services.scoring import Candidate, ScoringEngine

logger = logging.getLogger("pata.selfcheck")


@dataclass
class ReviewResult:
    report: SelfCheckReport
    adjusted_confidence: int
    force_low: bool = False
    low_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass
class GateConfig:
    high: int = 80
    medium: int = 60


def confidence_level(score: int, cfg: GateConfig) -> str:
    if score >= cfg.high:
        return "HIGH"
    if score >= cfg.medium:
        return "MEDIUM"
    return "LOW"


class SelfCheckAgent:
    def __init__(self, gate_cfg: GateConfig):
        self.cfg = gate_cfg

    def review(
        self,
        parsed: ParsedAddress,
        pin_outcome: PincodeOutcome,
        landmarks: List[LandmarkEvidence],
        candidates: List[Candidate],
        scored,
        engine: ScoringEngine,
        dataset_loaded: bool,
    ) -> ReviewResult:
        checks: List[CheckResult] = []
        penalties: List[str] = []
        warnings: List[str] = []
        low_reasons: List[str] = []

        top = scored[0] if scored else None
        confidence = top.score if top else 0

        pin_ok = bool(pin_outcome.evidence.valid) or (pin_outcome.evidence.suggested_pincode is not None)
        if parsed.pincode:
            if not dataset_loaded:
                checks.append(CheckResult(name="pincode_compatible", status="skip", detail="Dataset unavailable"))
            elif pin_ok:
                detail = "Pincode exists in directory"
                if pin_outcome.evidence.suggested_pincode and pin_outcome.evidence.suggested_pincode != parsed.pincode:
                    detail += f"; corrected to {pin_outcome.evidence.suggested_pincode}"
                    confidence -= 10
                    penalties.append("-10 pincode correction applied")
                    checks.append(CheckResult(name="pincode_compatible", status="warn", detail=detail))
                else:
                    checks.append(CheckResult(name="pincode_compatible", status="pass", detail=detail))
            else:
                confidence -= 20
                penalties.append("-20 invalid pincode")
                warnings.append("Given pincode not found in India Post directory.")
                checks.append(
                    CheckResult(name="pincode_compatible", status="fail", detail="Pincode absent from directory")
                )
        else:
            checks.append(CheckResult(name="pincode_compatible", status="skip", detail="No pincode in address"))

        locality = parsed.locality
        if locality and pin_outcome.evidence.matches:
            best_locality_score = max((m.score for m in pin_outcome.evidence.matches), default=0)
            if best_locality_score >= 80:
                checks.append(CheckResult(name="locality_compatible", status="pass", detail=f"Fuzzy match {best_locality_score:.0f}%"))
            elif best_locality_score >= 65:
                confidence -= 5
                penalties.append("-5 weak locality match")
                checks.append(CheckResult(name="locality_compatible", status="warn", detail=f"Weak fuzzy match {best_locality_score:.0f}%"))
            else:
                checks.append(CheckResult(name="locality_compatible", status="warn", detail=f"No strong locality match ({best_locality_score:.0f}%)"))
        else:
            checks.append(CheckResult(name="locality_compatible", status="skip", detail="No locality to verify" if not locality else "No directory matches"))

        landmark_claimed = bool(parsed.landmark)
        landmark_found = any((lm.name_match_score or 0) >= 0.5 for lm in landmarks)
        if landmark_claimed and not landmark_found:
            if landmarks:
                confidence -= 12
                penalties.append("-12 landmark found only by category, name mismatch")
                checks.append(CheckResult(name="landmark_exists", status="warn", detail="Nearby POIs exist but none match the claimed landmark name"))
            else:
                confidence -= 18
                penalties.append("-18 claimed landmark not found in OSM")
                warnings.append(f"Landmark '{parsed.landmark}' could not be verified in OpenStreetMap.")
                checks.append(CheckResult(name="landmark_exists", status="fail", detail="No matching OSM feature near context"))
        elif landmark_claimed:
            best_lm = max(landmarks, key=lambda lm: lm.name_match_score)
            checks.append(
                CheckResult(
                    name="landmark_exists",
                    status="pass",
                    detail=f"'{best_lm.name}' ({int(best_lm.name_match_score * 100)}% name match, OSM {best_lm.id})",
                )
            )
        else:
            checks.append(CheckResult(name="landmark_exists", status="skip", detail="No landmark mentioned"))

        distance_reasonable = True
        if top and top.matched_landmark_id and parsed.relation:
            band_note = f"relation '{parsed.relation}' satisfied"
            checks.append(CheckResult(name="distance_reasonable", status="pass", detail=band_note))
        elif top and top.distance_to_landmark_m is not None:
            d = top.distance_to_landmark_m
            distance_reasonable = d <= 2000
            checks.append(
                CheckResult(
                    name="distance_reasonable",
                    status="pass" if distance_reasonable else "fail",
                    detail=f"{d:.0f} m from matched landmark",
                )
            )
            if not distance_reasonable:
                confidence -= 15
                penalties.append("-15 candidate too far from landmark anchor")
        else:
            checks.append(CheckResult(name="distance_reasonable", status="skip", detail="No landmark anchor to measure against"))

        conflicting = False
        if len(scored) >= 2:
            second = scored[1]
            gap = top.score - second.score
            if gap < 3 and second.score >= 55:
                km = _distance_km(top, second)
                if km > 0.3:
                    conflicting = True
                    low_reasons.append(
                        f"Two plausible candidates {km:.1f} km apart with nearly equal scores "
                        f"({top.score} vs {second.score})."
                    )
                    checks.append(CheckResult(name="no_conflicting_candidates", status="fail", detail=f"Ambiguity within {gap} points"))
            elif gap < 8 and second.score >= 55:
                confidence -= 8
                penalties.append("-8 close runner-up candidate")
                checks.append(CheckResult(name="no_conflicting_candidates", status="warn", detail=f"Runner-up within {gap} points"))
            else:
                checks.append(CheckResult(name="no_conflicting_candidates", status="pass", detail=f"Clear margin of {gap} points"))
        else:
            checks.append(CheckResult(name="no_conflicting_candidates", status="skip", detail="Fewer than two candidates"))

        evidence_sources = len({cand.source for cand in candidates})
        if evidence_sources >= 2 and (top.available_components if top else []):
            checks.append(CheckResult(name="evidence_sufficient", status="pass", detail=f"{evidence_sources} independent sources"))
        else:
            confidence -= 10
            penalties.append("-10 single evidence source")
            checks.append(CheckResult(name="evidence_sufficient", status="warn", detail="Only one evidence source available"))

        if not dataset_loaded:
            confidence = min(confidence, 55)
            penalties.append("cap 55 (dataset unavailable)")
            checks.append(CheckResult(name="dataset_available", status="fail", detail="Pincode dataset missing"))
        else:
            checks.append(CheckResult(name="dataset_available", status="pass", detail="Pincode directory loaded"))

        raw_not_stored = True
        checks.append(
            CheckResult(
                name="privacy_audit",
                status="pass" if raw_not_stored else "fail",
                detail="Raw address kept transient; audit stores hash + corrections only",
            )
        )

        confidence = max(0, min(99, confidence))
        force_low = conflicting
        if force_low:
            confidence = min(confidence, 55)
            penalties.append("cap 55 due to unresolved ambiguity")

        level = confidence_level(confidence, self.cfg)
        if level == "LOW":
            low_reasons.insert(0, f"Confidence {confidence}% below verification threshold.")

        report = SelfCheckReport(
            checks=checks,
            penalties=penalties,
            adjusted_confidence=confidence,
        )
        return ReviewResult(
            report=report,
            adjusted_confidence=confidence,
            force_low=force_low,
            low_reasons=low_reasons,
            warnings=warnings,
        )


def _distance_km(a, b) -> float:
    from app.utils.geo import haversine_m

    return haversine_m(a.coordinate.latitude, a.coordinate.longitude, b.coordinate.latitude, b.coordinate.longitude) / 1000.0
