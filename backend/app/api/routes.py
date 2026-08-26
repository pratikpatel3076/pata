import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.models.schemas import (
    AuditEntry,
    ConfigResponse,
    HealthResponse,
    ResolveRequest,
    ResolveResponse,
)
from app.services.pipeline import resolve_address

logger = logging.getLogger("pata.api")

router = APIRouter(prefix="/api")


@router.post("/resolve", response_model=ResolveResponse)
async def post_resolve(payload: ResolveRequest, request: Request) -> ResolveResponse:
    ctx = request.app.state.pata
    try:
        return await resolve_address(ctx, payload)
    except Exception as exc:
        logger.exception("resolve failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Internal resolution error")


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    ctx = request.app.state.pata
    s = ctx.settings
    dataset_stats = ctx.dataset.stats()
    cache_items = ctx.landmark_agent.overpass.cache.stats()["items"]
    status = "ok" if dataset_stats["loaded"] else "degraded"
    return HealthResponse(
        status=status,
        version=s.version,
        environment=s.environment,
        dataset_loaded=bool(dataset_stats["loaded"]),
        dataset_records=int(dataset_stats["rows"]),
        cache_items=cache_items,
        overpass_endpoints=len(ctx.landmark_agent.overpass.endpoints),
        llm_configured=ctx.llm.available,
    )


@router.get("/config", response_model=ConfigResponse)
async def get_config(request: Request) -> ConfigResponse:
    ctx = request.app.state.pata
    s = ctx.settings
    dataset_stats = ctx.dataset.stats()
    return ConfigResponse(
        app_name=s.app_name,
        version=s.version,
        scoring_weights=s.weights,
        confidence_thresholds={
            "high": s.confidence_high,
            "medium": s.confidence_medium,
            "low": 0,
        },
        overpass_radius_m=s.overpass_radius_m,
        overpass_enabled=s.osm_enabled,
        geocoder_enabled=s.geocoder_enabled,
        llm_enabled=ctx.llm.available,
        max_address_chars=s.max_address_chars,
        dataset_loaded=bool(dataset_stats["loaded"]),
        dataset_records=int(dataset_stats["rows"]),
        cost_rates={
            "llm_input_per_1k_usd": s.cost_llm_input_per_1k_usd,
            "llm_output_per_1k_usd": s.cost_llm_output_per_1k_usd,
            "osm_overpass_usd": 0.0,
        },
    )


@router.get("/evidence/{request_id}", response_model=AuditEntry)
async def get_evidence(request_id: str, request: Request) -> AuditEntry:
    if len(request_id) > 64 or not all(c.isalnum() or c == "-" for c in request_id):
        raise HTTPException(status_code=400, detail="Invalid request id")
    entry = request.app.state.pata.audit.get(request_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Evidence not found or expired")
    return entry
