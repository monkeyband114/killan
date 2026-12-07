"""Nominatim forward (city -> area / bbox) and reverse (lat/lon -> street address) geocoding."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from .config import NOMINATIM_MIN_INTERVAL
from .http import SESSION, DiskCache, RateLimiter

log = logging.getLogger("killan.geocode")

NOMINATIM = "https://nominatim.openstreetmap.org"
_limiter = RateLimiter(NOMINATIM_MIN_INTERVAL)
_cache = DiskCache("nominatim")

STATE_NAMES = {
    "AL": "Alabama", "AZ": "Arizona", "FL": "Florida", "MO": "Missouri", "NC": "North Carolina",
    "PA": "Pennsylvania", "TN": "Tennessee", "TX": "Texas",
}


@dataclass
class Place:
    city: str
    state: str
    lat: float
    lon: float
    south: float
    west: float
    north: float
    east: float
    osm_type: str
    osm_id: int

    @property
    def overpass_area_id(self) -> Optional[int]:
        if self.osm_type == "relation":
            return 3600000000 + self.osm_id
        if self.osm_type == "way":
            return 2400000000 + self.osm_id
        return None

    @property
    def bbox(self) -> str:
        return f"{self.south},{self.west},{self.north},{self.east}"


def _get(path: str, params: dict) -> Optional[dict | list]:
    key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    hit = _cache.get(key)
    if hit is not None:
        return hit
    _limiter.wait()
    try:
        r = SESSION.get(NOMINATIM + path, params=params, timeout=30)
        if r.status_code != 200:
            log.warning("Nominatim %s -> HTTP %s", path, r.status_code)
            return None
        data = r.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("Nominatim %s failed: %s", path, exc)
        return None
    _cache.set(key, data)
    return data


def lookup_city(city: str, state: str) -> Optional[Place]:
    q = f"{city}, {STATE_NAMES.get(state, state)}, USA"
    data = _get("/search", {"q": q, "format": "json", "limit": 5, "addressdetails": 1})
    if not data:
        return None
    # Prefer administrative boundaries / places over POIs.
    ranked = sorted(
        data,
        key=lambda d: (
            d.get("osm_type") != "relation",
            d.get("class") not in ("boundary", "place"),
            -float(d.get("importance", 0)),
        ),
    )
    d = ranked[0]
    s, n, w, e = (float(x) for x in d["boundingbox"])
    return Place(
        city=city, state=state, lat=float(d["lat"]), lon=float(d["lon"]),
        south=s, west=w, north=n, east=e, osm_type=d["osm_type"], osm_id=int(d["osm_id"]),
    )


def reverse(lat: float, lon: float) -> Optional[dict]:
    """Return Nominatim address dict for a coordinate (house_number, road, postcode, city...)."""
    data = _get("/reverse", {"lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "format": "json", "zoom": 18})
    if not data or "address" not in data:
        return None
    return data["address"]
