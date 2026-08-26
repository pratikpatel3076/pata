from typing import List

from app.models.schemas import CostEstimate
from app.services.llm import LLMAdapter


class CostEstimator:
    def __init__(self, input_per_1k_usd: float, output_per_1k_usd: float):
        self.input_per_1k = input_per_1k_usd
        self.output_per_1k = output_per_1k_usd

    def estimate(
        self,
        llm: LLMAdapter,
        osm_calls: int,
        osm_cache_hits: int,
        geocoder_calls: int,
    ) -> CostEstimate:
        usage = llm.usage.snapshot()
        usd = 0.0
        if usage["prompt_tokens"]:
            usd += usage["prompt_tokens"] / 1000.0 * self.input_per_1k
        if usage["completion_tokens"]:
            usd += usage["completion_tokens"] / 1000.0 * self.output_per_1k
        notes: List[str] = []
        if usage["calls"] == 0:
            notes.append("No LLM calls: deterministic pipeline used (model cost $0).")
        else:
            notes.append(f"{usage['calls']} LLM call(s) used for difficult parsing.")
        notes.append("OSM Overpass/Nominatim are free public APIs; only call counts tracked.")
        return CostEstimate(
            usd=round(usd, 6),
            llm_calls=usage["calls"],
            llm_prompt_tokens=usage["prompt_tokens"],
            llm_completion_tokens=usage["completion_tokens"],
            osm_calls=osm_calls,
            osm_cache_hits=osm_cache_hits,
            geocoder_calls=geocoder_calls,
            notes=notes,
        )
