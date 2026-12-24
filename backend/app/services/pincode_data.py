import logging
import csv
import re
from typing import Dict, List, Optional, Set, Tuple

from rapidfuzz import fuzz, process

from app.models.schemas import Coordinate, PincodeMatch
from app.utils.geo import median_point

logger = logging.getLogger("pata.pincode_data")

COLUMN_ALIASES = {
    "officename": ["officename", "office name", "office", "officenameinblockcaps", "name"],
    "pincode": ["pincode", "pin code", "pin"],
    "officetype": ["officetype", "office type", "type"],
    "deliverystatus": ["deliverystatus", "delivery status", "delivery"],
    "divisionname": ["divisionname", "division"],
    "regionname": ["regionname", "region"],
    "circlename": ["circlename", "circle"],
    "taluk": ["taluk", "taluka", "tehsil", "mandal", "area"],
    "districtname": ["districtname", "district"],
    "statename": ["statename", "state"],
    "latitude": ["latitude", "lat"],
    "longitude": ["longitude", "long", "lon", "lng"],
}

REQUIRED_FIELDS = {"officename": "office_or_locality", "pincode": "pincode", "statename": "state"}


class PincodeRow:
    __slots__ = (
        "office",
        "locality",
        "pincode",
        "officetype",
        "delivery",
        "taluk",
        "district",
        "state",
        "latitude",
        "longitude",
        "search_text",
    )

    def __init__(self, office, locality, pincode, officetype, delivery, taluk, district, state, latitude, longitude):
        self.office = office
        self.locality = locality
        self.pincode = pincode
        self.officetype = officetype
        self.delivery = delivery
        self.taluk = taluk
        self.district = district
        self.state = state
        self.latitude = latitude
        self.longitude = longitude
        parts = [p for p in (office, locality, district) if p]
        self.search_text = ", ".join(parts)

    def to_match(self, match_type: str = "exact", score: float = 100.0) -> PincodeMatch:
        return PincodeMatch(
            pincode=self.pincode,
            office=self.office or None,
            locality=self.locality or None,
            taluk=self.taluk or None,
            district=self.district or None,
            state=self.state or None,
            latitude=self.latitude,
            longitude=self.longitude,
            match_type=match_type,
            score=round(score, 1),
        )


class DatasetError(Exception):
    pass


def normalize_pincode(value) -> Optional[str]:
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 6:
        return digits
    return None


def normalize_name(value) -> str:
    if not value:
        return ""
    s = str(value).lower()
    s = re.sub(r"[^a-z0-9\u0900-\u0D7F ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def tokenize(name: str) -> List[str]:
    return [t for t in normalize_name(name).split() if len(t) >= 3]


class PincodeDataset:
    def __init__(self):
        self.rows: List[PincodeRow] = []
        self.by_pincode: Dict[str, List[int]] = {}
        self.exact_name_index: Dict[str, List[int]] = {}
        self.token_index: Dict[str, Set[int]] = {}
        self.loaded = False
        self.error: Optional[str] = None
        self.source_path: Optional[str] = None

    def load(self, csv_path) -> int:
        try:
            with open(csv_path, "r", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                columns = reader.fieldnames or []
                records = list(reader)
        except FileNotFoundError as exc:
            self.error = f"Pincode dataset not found at {csv_path}"
            logger.warning("pincode dataset missing path=%s", csv_path)
            raise DatasetError(self.error) from exc
        except Exception as exc:
            self.error = f"Failed to read dataset: {type(exc).__name__}"
            logger.warning("pincode dataset read failure reason=%s", type(exc).__name__)
            raise DatasetError(self.error) from exc

        lowered = {c.strip().lower(): c for c in columns}
        col_map: Dict[str, str] = {}
        for canonical, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in lowered:
                    col_map[canonical] = lowered[alias]
                    break

        missing_required = [
            human
            for field, human in REQUIRED_FIELDS.items()
            if not (col_map.get(field) or (field == "officename" and col_map.get("taluk")))
        ]
        for required in ("pincode", "statename"):
            if required not in col_map:
                raise DatasetError(f"Dataset missing required column: {required}")
        if "officename" not in col_map and "taluk" not in col_map:
            raise DatasetError("Dataset must contain an office/locality name column")

        office_col = col_map.get("officename")
        locality_col = col_map.get("taluk")
        rows: List[PincodeRow] = []
        for rec in records:
            pin = normalize_pincode(rec.get(col_map["pincode"]))
            if not pin:
                continue
            office = str(rec.get(office_col, "")).strip() if office_col else ""
            locality = str(rec.get(locality_col, "")).strip() if locality_col else ""
            lat_raw = str(rec.get(col_map.get("latitude", ""), "")).strip()
            lon_raw = str(rec.get(col_map.get("longitude", ""), "")).strip()
            try:
                lat = float(lat_raw) if lat_raw else None
                lon = float(lon_raw) if lon_raw else None
                if lat is not None and (abs(lat) > 90 or abs(lat) < -90):
                    lat = None
                    lon = None
            except ValueError:
                lat = lon = None
            state = str(rec.get(col_map.get("statename", ""), "")).strip()
            district = str(rec.get(col_map.get("districtname", ""), "")).strip()
            row = PincodeRow(
                office=office,
                locality=locality,
                pincode=pin,
                officetype=str(rec.get(col_map.get("officetype", ""), "")).strip(),
                delivery=str(rec.get(col_map.get("deliverystatus", ""), "")).strip(),
                taluk=locality,
                district=district,
                state=state,
                latitude=lat,
                longitude=lon,
            )
            rows.append(row)

        if not rows:
            raise DatasetError("Dataset contained zero valid rows")

        self.rows = rows
        self.by_pincode = {}
        self.exact_name_index = {}
        self.token_index = {}
        for idx, row in enumerate(rows):
            self.by_pincode.setdefault(row.pincode, []).append(idx)
            names = {row.office, row.locality} - {""}
            for name in names:
                normed = normalize_name(name)
                if normed:
                    self.exact_name_index.setdefault(normed, []).append(idx)
                for token in tokenize(name):
                    self.token_index.setdefault(token, set()).add(idx)
        self.loaded = True
        self.error = None
        self.source_path = str(csv_path)
        logger.info(
            "pincode dataset loaded rows=%s pincodes=%s tokens=%s",
            len(self.rows),
            len(self.by_pincode),
            len(self.token_index),
        )
        return len(self.rows)

    def stats(self) -> Dict[str, object]:
        return {
            "loaded": self.loaded,
            "rows": len(self.rows),
            "pincodes": len(self.by_pincode),
            "error": self.error,
        }

    def by_pin(self, pin: Optional[str]) -> List[PincodeRow]:
        if not pin:
            return []
        idxs = self.by_pincode.get(pin, [])
        return [self.rows[i] for i in idxs]

    def centroid_for_pin(self, pin: Optional[str]) -> Optional[Coordinate]:
        rows = self.by_pin(pin)
        points = [(r.latitude, r.longitude) for r in rows if r.latitude is not None and r.longitude is not None]
        med = median_point(points)
        if med:
            return Coordinate(latitude=med[0], longitude=med[1])
        return None

    def fuzzy_search(
        self,
        query: str,
        restrict_state: Optional[str] = None,
        restrict_district: Optional[str] = None,
        limit: int = 8,
        score_cutoff: float = 60.0,
    ) -> List[Tuple[PincodeRow, float]]:
        if not query or not self.loaded:
            return []
        norm_query = normalize_name(query)
        if not norm_query:
            return []

        candidate_ids: Set[int] = set()
        for tok in tokenize(query):
            candidate_ids |= self.token_index.get(tok, set())
        if not candidate_ids:
            for tok2 in _prefix_tokens(norm_query):
                for key, ids in self.token_index.items():
                    if key.startswith(tok2):
                        candidate_ids |= ids
                        break
        if not candidate_ids:
            return []

        pool = sorted(candidate_ids)
        choices = [self.rows[i].search_text for i in pool]
        results = process.extract(
            norm_query,
            choices,
            scorer=_combined_scorer,
            limit=limit * 4,
            score_cutoff=score_cutoff,
        )
        scored: List[Tuple[PincodeRow, float]] = []
        for text, score, pos in results:
            row = self.rows[pool[pos]]
            if restrict_state and row.state and normalize_name(row.state) != normalize_name(restrict_state):
                continue
            if restrict_district and row.district and normalize_name(restrict_district) not in normalize_name(row.district):
                continue
            scored.append((row, score))
        scored.sort(key=lambda t: -t[1])
        seen = set()
        out: List[Tuple[PincodeRow, float]] = []
        for row, score in scored:
            key = (row.pincode, normalize_name(row.search_text))
            if key in seen:
                continue
            seen.add(key)
            out.append((row, score))
            if len(out) >= limit:
                break
        return out

    def exact_locality_lookup(self, name: str) -> List[PincodeRow]:
        normed = normalize_name(name)
        idxs = self.exact_name_index.get(normed, [])
        return [self.rows[i] for i in idxs]


def _prefix_tokens(norm_query: str, max_len: int = 5) -> List[str]:
    words = norm_query.split()
    return [w[:max_len] for w in words if len(w) >= max_len]


def _combined_scorer(query: str, choice: str, **kwargs) -> float:
    return max(
        fuzz.token_set_ratio(query, choice),
        fuzz.partial_ratio(query, choice),
        fuzz.WRatio(query, choice),
    )
