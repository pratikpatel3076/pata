from functools import lru_cache
import json
from pathlib import Path
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

DEFAULT_WEIGHTS = {
    "pincode": 25,
    "locality": 20,
    "city_state": 15,
    "landmark_name": 20,
    "relation_distance": 15,
    "street_text": 5,
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PATA_", env_file=".env", extra="ignore")

    app_name: str = "PATA – AI Indian Address Resolver"
    version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    max_address_chars: int = 400

    pincode_csv_path: Path = BACKEND_DIR / "data" / "pincodes.csv"

    overpass_endpoints: List[str] = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]
    overpass_timeout_s: float = 8.0
    overpass_retries: int = 1
    overpass_min_interval_s: float = 1.0
    overpass_radius_m: int = 1500
    overpass_max_results: int = 25
    osm_enabled: bool = True

    cache_ttl_s: int = 1800
    cache_max_items: int = 4096
    cache_disk_path: Optional[Path] = BACKEND_DIR / "data" / ".osm_cache.json"

    geocoder_enabled: bool = True
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    nominatim_timeout_s: float = 6.0
    nominatim_min_interval_s: float = 1.1
    contact_email: str = "pata-demo@example.com"

    confidence_high: int = 80
    confidence_medium: int = 60

    scoring_weights_json: str = json.dumps(DEFAULT_WEIGHTS)

    llm_base_url: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 8.0
    llm_max_output_tokens: int = 500

    cost_llm_input_per_1k_usd: float = 0.00015
    cost_llm_output_per_1k_usd: float = 0.0006

    audit_max_entries: int = 1000

    @property
    def weights(self) -> dict:
        try:
            parsed = json.loads(self.scoring_weights_json)
            merged = {**DEFAULT_WEIGHTS, **{k: float(v) for k, v in parsed.items()}}
            return {k: max(0.0, v) for k, v in merged.items()}
        except (json.JSONDecodeError, TypeError, ValueError):
            return dict(DEFAULT_WEIGHTS)


@lru_cache
def get_settings() -> Settings:
    return Settings()
