from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class ResolveRequest(BaseModel):
    address: str = Field(..., min_length=4, max_length=400)

    @field_validator("address")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("address must contain visible text")
        return v.strip()


class Coordinate(BaseModel):
    latitude: float
    longitude: float


class ParsedAddress(BaseModel):
    house: Optional[str] = None
    street: Optional[str] = None
    locality: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    landmark: Optional[str] = None
    landmark_category: Optional[str] = None
    relation: Optional[str] = None
    script: str = "latin"
    language: str = "English/Hinglish (Roman script)"
    raw_tokens: List[str] = Field(default_factory=list)


class Correction(BaseModel):
    field: str
    original: str
    corrected: str
    reason: str
    evidence: str


class PincodeMatch(BaseModel):
    pincode: str
    office: Optional[str] = None
    locality: Optional[str] = None
    taluk: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    match_type: str = "exact"
    score: float = 100.0


class PincodeEvidence(BaseModel):
    queried: Optional[str] = None
    valid: bool = False
    dataset_loaded: bool = True
    record_count: int = 0
    centroid: Optional[Coordinate] = None
    matches: List[PincodeMatch] = Field(default_factory=list)
    suggested_pincode: Optional[str] = None
    suggestion_score: Optional[float] = None
    compatibility: Dict[str, Any] = Field(default_factory=dict)
    note: Optional[str] = None


class LandmarkEvidence(BaseModel):
    id: str
    name: str
    category: Optional[str] = None
    latitude: float
    longitude: float
    distance_from_context_m: Optional[float] = None
    source: Literal["osm"] = "osm"
    matched_via: str = "name"
    name_match_score: float = 0.0
    tags: Dict[str, str] = Field(default_factory=dict)


class GeocodeEvidence(BaseModel):
    label: str
    latitude: float
    longitude: float
    source: str = "nominatim"
    importance: Optional[float] = None


class CandidateScore(BaseModel):
    id: str
    label: str
    source: str
    coordinate: Coordinate
    score: int = 0
    components: Dict[str, float] = Field(default_factory=dict)
    available_components: List[str] = Field(default_factory=list)
    weights_used: Dict[str, float] = Field(default_factory=dict)
    matched_landmark_id: Optional[str] = None
    distance_to_landmark_m: Optional[float] = None
    notes: List[str] = Field(default_factory=list)


class CheckResult(BaseModel):
    name: str
    status: Literal["pass", "warn", "fail", "skip"]
    detail: str


class SelfCheckReport(BaseModel):
    checks: List[CheckResult] = Field(default_factory=list)
    penalties: List[str] = Field(default_factory=list)
    adjusted_confidence: Optional[int] = None


class Timing(BaseModel):
    total_ms: int = 0
    internal_ms: int = 0
    external_ms: int = 0
    stages_ms: Dict[str, int] = Field(default_factory=dict)


class CostEstimate(BaseModel):
    usd: float = 0.0
    llm_calls: int = 0
    llm_prompt_tokens: int = 0
    llm_completion_tokens: int = 0
    osm_calls: int = 0
    osm_cache_hits: int = 0
    geocoder_calls: int = 0
    notes: List[str] = Field(default_factory=list)


class ResolveResponse(BaseModel):
    request_id: str
    original_address: str
    normalized_address: str
    coordinates: Optional[Coordinate] = None
    confidence: int = 0
    confidence_level: Literal["HIGH", "MEDIUM", "LOW"] = "LOW"
    needs_verification: bool = True
    verification_note: Optional[str] = None
    parsed: ParsedAddress
    pincode_evidence: PincodeEvidence
    landmark_evidence: List[LandmarkEvidence] = Field(default_factory=list)
    candidate_scores: List[CandidateScore] = Field(default_factory=list)
    selected_candidate_id: Optional[str] = None
    reasons: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    corrections: List[Correction] = Field(default_factory=list)
    self_check: SelfCheckReport = Field(default_factory=SelfCheckReport)
    timing: Timing = Field(default_factory=Timing)
    estimated_cost: CostEstimate = Field(default_factory=CostEstimate)
    degraded_mode: bool = False


class AuditEntry(BaseModel):
    request_id: str
    timestamp_utc: str
    corrections: List[Correction] = Field(default_factory=list)
    evidence_ids: List[str] = Field(default_factory=list)
    final_coordinates: Optional[Coordinate] = None
    confidence: int = 0
    confidence_level: str = "LOW"
    processing_time_ms: int = 0
    estimated_cost_usd: float = 0.0
    warnings_count: int = 0
    address_hash_prefix: str = ""
    note: str = "Raw address intentionally not stored (privacy)."


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    dataset_loaded: bool
    dataset_records: int
    cache_items: int
    overpass_endpoints: int
    llm_configured: bool


class ConfigResponse(BaseModel):
    app_name: str
    version: str
    scoring_weights: Dict[str, float]
    confidence_thresholds: Dict[str, int]
    overpass_radius_m: int
    overpass_enabled: bool
    geocoder_enabled: bool
    llm_enabled: bool
    max_address_chars: int
    dataset_loaded: bool
    dataset_records: int
    cost_rates: Dict[str, float]
