import logging
import time
import uuid
from dataclasses import dataclass
from typing import List, Optional

from app.agents.candidate import CandidateAgent, geocode_fallback
from app.agents.landmark import LandmarkAgent
from app.agents.parser import ParserAgent
from app.agents.pincode import PincodeAgent, PincodeOutcome
from app.agents.self_check import GateConfig, SelfCheckAgent, confidence_level
from app.models.schemas import (
    CandidateScore,
    Correction,
    Coordinate,
    GeocodeEvidence,
    LandmarkEvidence,
    ParsedAddress,
    ResolveRequest,
    ResolveResponse,
    SelfCheckReport,
    Timing,
)
from app.services.audit import AuditStore
from app.services.cost import CostEstimator
from app.services.overpass import OverpassClient
from app.services.scoring import Candidate, ScoringContext, ScoringEngine
from app.utils.geo import haversine_m

logger = logging.getLogger("pata.pipeline")

COMPONENT_EXPLAIN = {
    "pincode": "inside the verified pincode area",
    "locality": "matches the stated locality/post office",
    "city_state": "consistent with city/district/state evidence",
    "landmark_name": "name-matches the claimed landmark in OSM",
    "relation_distance": "distance fits the stated relation (near/opposite/...)",
    "street_text": "textually similar to street/house parts of the input",
}


@dataclass
class PataContext:
    settings: object
    dataset: object
    parser: ParserAgent
    pincode_agent: PincodeAgent
    landmark_agent: LandmarkAgent
    candidate_agent: CandidateAgent
    nominatim: object
    llm: object
    cost_estimator: CostEstimator
    audit: AuditStore


def build_scoring_context(
    parsed: ParsedAddress,
    pin_outcome: PincodeOutcome,
    landmarks: List[LandmarkEvidence],
    weights: dict,
) -> ScoringContext:
    centroid = pin_outcome.centroid or pin_outcome.evidence.centroid
    best_row = pin_outcome.best_row
    return ScoringContext(
        parsed=parsed,
        pin_centroid_lat=centroid.latitude if centroid else None,
        pin_centroid_lon=centroid.longitude if centroid else None,
        pin_district=best_row.district if best_row else None,
        pin_state=best_row.state if best_row else None,
        landmarks=landmarks,
        dataset_loaded=pin_outcome.evidence.dataset_loaded if pin_outcome.evidence else True,
        weights=dict(weights),
    )


async def resolve_address(ctx: PataContext, request: ResolveRequest) -> ResolveResponse:
    t_start = time.perf_counter()
    request_id = str(uuid.uuid4())
    stages_ms: dict = {}
    warnings: List[str] = []
    corrections: List[Correction] = []
    external_ms = 0
    degraded = False

    t0 = time.perf_counter()
    outcome = await ctx.parser.parse(request.address)
    parsed = outcome.parsed
    corrections.extend(outcome.corrections)
    stages_ms["parse"] = int((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    pin_outcome = ctx.pincode_agent.verify(parsed)
    corrections.extend(pin_outcome.corrections)
    warnings.extend(pin_outcome.warnings)
    stages_ms["pincode"] = int((time.perf_counter() - t0) * 1000)

    context_coord: Optional[Coordinate] = pin_outcome.centroid or pin_outcome.evidence.centroid
    geocodes: List[GeocodeEvidence] = []
    if context_coord is None:
        t0 = time.perf_counter()
        geocodes = await geocode_fallback(ctx.nominatim, parsed)
        external_ms += int((time.perf_counter() - t0) * 1000)
        if geocodes:
            context_coord = Coordinate(latitude=geocodes[0].latitude, longitude=geocodes[0].longitude)
            warnings.append("No pincode anchor; used public geocoder as coarse context only.")
        else:
            warnings.append("Could not establish any geographic context for this address.")

    landmarks: List[LandmarkEvidence] = []
    if parsed.landmark and context_coord is not None:
        t0 = time.perf_counter()
        lm_outcome = await ctx.landmark_agent.find(
            parsed,
            context_coord,
            context_label="pincode area" if pin_outcome.evidence.valid else "approximate locality",
            radius_m=ctx.settings.overpass_radius_m,
        )
        external_ms += lm_outcome.meta.external_ms
        landmarks = lm_outcome.landmarks
        warnings.extend(lm_outcome.warnings)
        if lm_outcome.meta.degraded:
            degraded = True
        if not landmarks:
            warnings.append("Resolution proceeds without landmark evidence; expect reduced confidence.")
    stages_ms["landmarks"] = int((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    bundle = ctx.candidate_agent.generate(parsed, pin_outcome, landmarks, geocodes if not pin_outcome.evidence.valid else [])
    warnings.extend(bundle.warnings)

    scoring_engine = ScoringEngine(ctx.settings.weights)
    scoring_ctx = build_scoring_context(parsed, pin_outcome, landmarks, ctx.settings.weights)
    scored: List[CandidateScore] = [scoring_engine.score(cand, scoring_ctx) for cand in bundle.candidates]
    scored.sort(key=lambda s: (-s.score, s.id))
    stages_ms["candidates+scoring"] = int((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    gate_cfg = GateConfig(high=ctx.settings.confidence_high, medium=ctx.settings.confidence_medium)
    self_check = SelfCheckAgent(gate_cfg)
    review = self_check.review(
        parsed=parsed,
        pin_outcome=pin_outcome,
        landmarks=landmarks,
        candidates=bundle.candidates,
        scored=scored,
        engine=scoring_engine,
        dataset_loaded=ctx.dataset.loaded,
    )
    corrections.extend([])
    warnings.extend(review.warnings)
    final_confidence = review.adjusted_confidence
    level = confidence_level(final_confidence, gate_cfg)
    needs_verification = level == "LOW"
    stages_ms["self_check"] = int((time.perf_counter() - t0) * 1000)

    selected = scored[0] if scored and not review.force_low else None
    if scored and review.force_low and scored[0].source == "verified_address":
        selected = scored[0]
    if scored and review.force_low and scored[0].source != "verified_address":
        top2_gap = scored[0].score - (scored[1].score if len(scored) > 1 else 0)
        if top2_gap < 3:
            selected = None
        else:
            selected = scored[0]

    reasons = _build_reasons(parsed, pin_outcome, landmarks, scored, selected, review, corrections)

    total_ms = int((time.perf_counter() - t_start) * 1000)
    timing = Timing(
        total_ms=total_ms,
        internal_ms=max(0, total_ms - external_ms),
        external_ms=external_ms,
        stages_ms=stages_ms,
    )

    osm_stats = ctx.landmark_agent.overpass.cache.stats()
    cost = ctx.cost_estimator.estimate(
        llm=ctx.llm,
        osm_calls=ctx.landmark_agent.overpass.calls,
        osm_cache_hits=osm_stats["hits"],
        geocoder_calls=getattr(ctx.nominatim, "calls", 0),
    )

    coordinates = selected.coordinate if selected else None
    verification_note = (
        "; ".join(review.low_reasons) + " Please verify before use." if needs_verification else None
    )

    response = ResolveResponse(
        request_id=request_id,
        original_address=request.address,
        normalized_address=outcome.normalized_address or request.address,
        coordinates=coordinates,
        confidence=final_confidence,
        confidence_level=level,
        needs_verification=needs_verification,
        verification_note=verification_note,
        parsed=parsed,
        pincode_evidence=pin_outcome.evidence,
        landmark_evidence=landmarks[:8],
        candidate_scores=scored[:8],
        selected_candidate_id=selected.id if selected else None,
        reasons=reasons,
        warnings=list(dict.fromkeys(warnings)),
        corrections=corrections,
        self_check=review.report,
        timing=timing,
        estimated_cost=cost,
        degraded_mode=degraded or not ctx.dataset.loaded,
    )

    evidence_ids = [lm.id for lm in landmarks[:10]] + [m.office or "" for m in pin_outcome.evidence.matches[:5]]
    ctx.audit.record(
        request_id=request_id,
        corrections=corrections,
        evidence_ids=[e for e in evidence_ids if e],
        coordinates=coordinates,
        confidence=final_confidence,
        confidence_level=level,
        processing_time_ms=total_ms,
        estimated_cost_usd=cost.usd,
        warnings_count=len(response.warnings),
        original_address_for_hash_only=request.address,
    )

    logger.info(
        "resolve done request_id=%s ms=%s conf=%s level=%s candidates=%s",
        request_id,
        total_ms,
        final_confidence,
        level,
        len(scored),
    )
    return response


def _build_reasons(
    parsed: ParsedAddress,
    pin_outcome: PincodeOutcome,
    landmarks: List[LandmarkEvidence],
    scored: List[CandidateScore],
    selected: Optional[CandidateScore],
    review,
    corrections: List[Correction],
) -> List[str]:
    reasons: List[str] = []
    if not scored:
        reasons.append("No candidate could be generated from available evidence.")
        return reasons

    if selected is None:
        reasons.append(
            "No location was auto-selected because evidence is ambiguous or insufficient "
            "(LOW CONFIDENCE). Manual verification required."
        )
        for lr in review.low_reasons:
            reasons.append(lr)
        reasons.append(f"Top-scoring candidate for reference: '{scored[0].label}' ({scored[0].score}%).")
        return reasons

    runner_up_gap = None
    if len(scored) > 1:
        runner_up_gap = scored[0].score - scored[1].score

    reasons.append(
        f"Selected '{selected.label}' ({selected.source}) with {selected.score}/100 weighted evidence score."
    )
    ranked = sorted(
        [(k, v) for k, v in selected.components.items() if v >= 0],
        key=lambda kv: -(selected.weights_used.get(kv[0], 0) * kv[1]),
    )
    for comp, val in ranked:
        w = selected.weights_used.get(comp, 0)
        points = round(w * val, 1)
        reasons.append(f"+{points}/{w} {comp}: {COMPONENT_EXPLAIN.get(comp, comp)} ({int(val * 100)}%).")

    unavailable = [k for k, v in selected.components.items() if v < 0]
    if unavailable:
        reasons.append(
            f"Components not applicable to this address were excluded from weighting: {', '.join(unavailable)}."
        )

    if landmarks and selected.matched_landmark_id:
        lm = next((l for l in landmarks if l.id == selected.matched_landmark_id), None)
        if lm:
            d = haversine_m(
                selected.coordinate.latitude, selected.coordinate.longitude, lm.latitude, lm.longitude
            )
            rel = f" ({parsed.relation} '{parsed.landmark}')" if parsed.relation else ""
            reasons.append(
                f"Anchored to real OSM feature '{lm.name}' [{lm.id}]{rel}; candidate is {d:.0f} m from it."
            )

    if pin_outcome.evidence.valid:
        reasons.append(
            f"Pincode {parsed.pincode} verified against India Post directory"
            + (f" ({pin_outcome.best_row.district}, {pin_outcome.best_row.state})" if pin_outcome.best_row else "")
            + "."
        )
    elif pin_outcome.evidence.suggested_pincode:
        reasons.append(
            f"Given pincode replaced by directory-evidenced pincode {pin_outcome.evidence.suggested_pincode}."
        )

    if runner_up_gap is not None:
        reasons.append(
            f"Runner-up candidate trails by {runner_up_gap} points."
            if runner_up_gap >= 3
            else f"Runner-up is close behind ({runner_up_gap} points) — flagged by self-check."
        )

    if corrections:
        applied = ", ".join(sorted({c.field for c in corrections}))
        reasons.append(f"Auditable corrections applied during parsing/verification: {applied}.")

    return reasons
