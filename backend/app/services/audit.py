import hashlib
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Dict, Optional

from app.models.schemas import AuditEntry, Coordinate


class AuditStore:
    """In-memory audit trail. Deliberately stores NO raw address text —
    only a hash prefix for correlation, plus corrections/evidence metadata."""

    def __init__(self, max_entries: int = 1000):
        self._entries: "deque[AuditEntry]" = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def record(
        self,
        request_id: str,
        corrections,
        evidence_ids,
        coordinates: Optional[Coordinate],
        confidence: int,
        confidence_level: str,
        processing_time_ms: int,
        estimated_cost_usd: float,
        warnings_count: int,
        original_address_for_hash_only: str,
    ) -> AuditEntry:
        address_hash_prefix = hashlib.sha256(original_address_for_hash_only.encode("utf-8")).hexdigest()[:12]
        entry = AuditEntry(
            request_id=request_id,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            corrections=list(corrections),
            evidence_ids=list(evidence_ids)[:50],
            final_coordinates=coordinates,
            confidence=confidence,
            confidence_level=confidence_level,
            processing_time_ms=processing_time_ms,
            estimated_cost_usd=estimated_cost_usd,
            warnings_count=warnings_count,
            address_hash_prefix=address_hash_prefix,
        )
        with self._lock:
            self._entries.append(entry)
        return entry

    def get(self, request_id: str) -> Optional[AuditEntry]:
        with self._lock:
            for entry in reversed(self._entries):
                if entry.request_id == request_id:
                    return entry
        return None

    def recent(self, limit: int = 20):
        with self._lock:
            items = list(self._entries)[-limit:]
        return list(reversed(items))
