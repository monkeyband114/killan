"""Yelp Fusion source (category: apartments). Optional: needs YELP_API_KEY."""
from __future__ import annotations

import logging
import os

from ..geocode import Place
from ..http import SESSION, DiskCache
from ..models import Lead

log = logging.getLogger("killan.yelp")
_cache = DiskCache("yelp")

NAME = "yelp"
ENDPOINT = "https://api.yelp.com/v3/businesses/search"


def available() -> bool:
    return bool(os.environ.get("YELP_API_KEY"))


def fetch(place: Place, limit_total: int = 200) -> list[Lead]:
    key = os.environ.get("YELP_API_KEY", "")
    if not key:
        return []
    leads: list[Lead] = []
    location = f"{place.city}, {place.state}"
    for offset in range(0, limit_total, 50):
        ck = f"{location}|{offset}"
        data = _cache.get(ck)
        if data is None:
            r = SESSION.get(ENDPOINT, params={
                "location": location, "categories": "apartments", "limit": 50, "offset": offset,
            }, headers={"Authorization": f"Bearer {key}"}, timeout=30)
            if r.status_code != 200:
                log.warning("Yelp HTTP %s: %s", r.status_code, r.text[:200])
                break
            data = r.json().get("businesses", [])
            _cache.set(ck, data)
        if not data:
            break
        for b in data:
            loc = b.get("location", {})
            addr1 = (loc.get("address1") or "").strip()
            num, _, street = addr1.partition(" ")
            if not num.isdigit():
                num, street = "", addr1
            leads.append(Lead(
                name=b.get("name", ""), city=loc.get("city") or place.city, state=place.state,
                source=NAME, source_ref=b.get("url", ""), street_number=num, street=street,
                postcode=loc.get("zip_code", ""), phone=b.get("display_phone", ""),
                lat=b.get("coordinates", {}).get("latitude"), lon=b.get("coordinates", {}).get("longitude"),
            ))
        if len(data) < 50:
            break
    log.info("[yelp] %s: %d businesses", location, len(leads))
    return leads
