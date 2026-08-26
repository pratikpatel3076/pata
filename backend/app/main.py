import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.candidate import CandidateAgent
from app.agents.landmark import LandmarkAgent
from app.agents.parser import ParserAgent
from app.agents.pincode import PincodeAgent, load_dataset_safely
from app.api.routes import router
from app.config import get_settings
from app.services.audit import AuditStore
from app.services.cost import CostEstimator
from app.services.geocoder import NominatimClient
from app.services.llm import LLMAdapter
from app.services.overpass import OverpassClient
from app.services.pipeline import PataContext
from app.services.pincode_data import PincodeDataset

logger = logging.getLogger("pata.main")


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_components(settings):
    dataset = PincodeDataset()
    overpass = OverpassClient(
        endpoints=settings.overpass_endpoints if settings.osm_enabled else [],
        timeout_s=settings.overpass_timeout_s,
        retries=settings.overpass_retries,
        min_interval_s=settings.overpass_min_interval_s,
        cache_ttl_s=settings.cache_ttl_s,
        cache_max_items=settings.cache_max_items,
    )
    nominatim = NominatimClient(
        url=settings.nominatim_url,
        timeout_s=settings.nominatim_timeout_s,
        min_interval_s=settings.nominatim_min_interval_s,
        contact_email=settings.contact_email,
    )
    llm = LLMAdapter(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_s=settings.llm_timeout_s,
    )
    load_dataset_safely(dataset, settings.pincode_csv_path)
    ctx = PataContext(
        settings=settings,
        dataset=dataset,
        parser=ParserAgent(llm),
        pincode_agent=PincodeAgent(dataset),
        landmark_agent=LandmarkAgent(overpass),
        candidate_agent=CandidateAgent(nominatim),
        nominatim=nominatim,
        llm=llm,
        cost_estimator=CostEstimator(
            input_per_1k_usd=settings.cost_llm_input_per_1k_usd,
            output_per_1k_usd=settings.cost_llm_output_per_1k_usd,
        ),
        audit=AuditStore(max_entries=settings.audit_max_entries),
    )
    return ctx, overpass, nominatim


def create_app() -> FastAPI:
    settings = get_settings()
    _setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ctx, overpass, nominatim = create_components(settings)
        app.state.pata = ctx
        logger.info(
            "PATA ready environment=%s llm=%s records=%s",
            settings.environment,
            "on" if ctx.llm.available else "off",
            len(ctx.dataset.rows),
        )
        try:
            yield
        finally:
            await overpass.close()
            await nominatim.close()
            logger.info("PATA shutdown complete")

    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description="Resolves messy Indian addresses into geocoded coordinates using "
        "pincode directory evidence, live OSM landmarks and deterministic scoring.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request, exc):
        logger.error("unhandled api error path=%s type=%s", request.url.path, type(exc).__name__)
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    return app


app = create_app()
