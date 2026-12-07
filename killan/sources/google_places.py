"""Google Places (New) Text Search source. Optional: needs GOOGLE_PLACES_API_KEY."""
from __future__ import annotations

import logging
import os
import time

from ..geocode import Place
from ..http import SESSION, DiskCache
from ..models import Lead

log = logging.getLogger("killan.google")
_cache = DiskCache("google_places")

NAME = "google"
ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.addressComponents",
    "places.location", "places.websiteUri", "places.nationalPhoneNumber", "places.googleMapsUri",
    "places.primaryType", "nextPageToken",
])
QUERIES = [
    "apartment complex in {city}, {state}",
    "apartments for rent in {city}, {state}",
    "luxury apartments in {city}, {state}",
    "apartment homes {city} {state}",
    "affordable apartments in {city}, {state}",
    "townhomes for rent in {city}, {state}",
    "senior apartments in {city}, {state}",
]


def available() -> bool:
    return bool(os.environ.get("GOOGLE_PLACES_API_KEY"))


def _component(comps: list[dict], kind: str) -> str:
    for c in comps or []:
        if kind in c.get("types", []):
            return c.get("longText", "") or c.get("shortText", "")
    return ""


def _search(query: str, key: str, max_pages: int = 3) -> list[dict]:
    hit = _cache.get(query)
    if hit is not None:
        return hit
    out: list[dict] = []
    token = None
    for _ in range(max_pages):
        body = {"textQuery": query, "pageSize": 20, "includedType": "apartment_complex"}
        if token:
            body["pageToken"] = token
        r = SESSION.post(ENDPOINT, json=body, headers={
            "X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELD_MASK, "Content-Type": "application/json",
        }, timeout=30)
        if r.status_code != 200:
            log.warning("Google Places HTTP %s: %s", r.status_code, r.text[:200])
            break
        data = r.json()
        out.extend(data.get("places", []))
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(1.5)
    _cache.set(query, out)
    return out


def fetch(place: Place) -> list[Lead]:
    key = os.environ.get("GOOGLE_PLACES_API_KEY", "")
    if not key:
        return []
    leads: list[Lead] = []
    for tmpl in QUERIES:
        for p in _search(tmpl.format(city=place.city, state=place.state), key):
            comps = p.get("addressComponents", [])
            loc = p.get("location", {})
            leads.append(Lead(
                name=p.get("displayName", {}).get("text", ""),
                city=_component(comps, "locality") or place.city,
                state=place.state,
                source=NAME,
                source_ref=p.get("googleMapsUri", ""),
                street_number=_component(comps, "street_number"),
                street=_component(comps, "route"),
                postcode=_component(comps, "postal_code"),
                phone=p.get("nationalPhoneNumber", ""),
                website=p.get("websiteUri", ""),
                lat=loc.get("latitude"), lon=loc.get("longitude"),
                property_type=p.get("primaryType", "apartment_complex"),
            ))
    log.info("[google] %s, %s: %d places", place.city, place.state, len(leads))
    return leads
