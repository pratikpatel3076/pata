import math
from typing import Optional

from geopy.distance import geodesic


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return geodesic((lat1, lon1), (lat2, lon2)).kilometers


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if lat1 == lat2 and lon1 == lon2:
        return 0.0
    return round(haversine_km(lat1, lon1, lat2, lon2) * 1000.0, 1)


def midpoint(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> tuple:
    return ((lat1 + lat2) / 2.0, (lon1 + lon2) / 2.0)


def median_point(points: list) -> Optional[tuple]:
    valid = [(lat, lon) for lat, lon in points if lat is not None and lon is not None]
    if not valid:
        return None
    lats = sorted(p[0] for p in valid)
    lons = sorted(p[1] for p in valid)
    n = len(valid)
    mid = n // 2
    lat = lats[mid] if n % 2 else (lats[mid - 1] + lats[mid]) / 2
    lon = lons[mid] if n % 2 else (lons[mid - 1] + lons[mid]) / 2
    return (round(lat, 6), round(lon, 6))


def distance_decay(distance_m: float, inner_m: float, outer_m: float) -> float:
    if distance_m <= inner_m:
        return 1.0
    if distance_m >= outer_m:
        return 0.0
    ratio = (distance_m - inner_m) / max(outer_m - inner_m, 1e-6)
    return round(max(0.0, 1.0 - ratio), 3)


def band_score(distance_m: float, ideal_lo_m: float, ideal_hi_m: float, fade_out_m: float) -> float:
    if distance_m < ideal_lo_m:
        overshoot = ideal_lo_m - distance_m
        tolerance = max(ideal_lo_m, 1.0)
        penalty = min(0.35, overshoot / (tolerance * 4.0))
        return round(1.0 - penalty, 3)
    if distance_m <= ideal_hi_m:
        return 1.0
    if distance_m >= fade_out_m:
        return 0.0
    ratio = (distance_m - ideal_hi_m) / max(fade_out_m - ideal_hi_m, 1e-6)
    return round(max(0.0, 1.0 - ratio * ratio), 3)


def bearing_hint(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    if abs(dlat) > abs(dlon):
        return "north" if dlat > 0 else "south"
    return "east" if dlon > 0 else "west" if dlon < 0 else "same spot"
