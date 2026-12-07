"""OpenStreetMap / Overpass source: named apartment buildings and complexes."""
from __future__ import annotations

import logging
import re
import time
from typing import Iterable

from ..config import OVERPASS_ENDPOINTS
from ..geocode import Place
from ..http import SESSION, DiskCache
from ..models import Lead

log = logging.getLogger("killan.osm")
_cache = DiskCache("overpass")

NAME = "osm"

# Tag filters that identify apartment complexes / multifamily buildings.
FILTERS = [
    '["building"="apartments"]["name"]',
    '["residential"="apartments"]["name"]',
    '["landuse"="residential"]["residential"="apartments"]["name"]',
    '["building"="residential"]["building:flats"]["name"]',
    '["amenity"="apartments"]["name"]',
]

SENIOR_HINTS = ("senior", "assisted", "retirement", "nursing", "elder", "55+")
STUDENT_HINTS = ("student", "university", "campus housing", "dorm")


def available() -> bool:
    return True


# Markets whose admin boundary yields fewer than this many hits (small CDPs such as
# Spring, TX) get a second pass over a radius around the city centre.
MIN_AREA_HITS = 40
FALLBACK_RADIUS_M = 12000

GENERIC_NAME = re.compile(
    r"^(building|bldg|block|unit|phase|tower|bld|apartment|apartments|apts?|residence hall|"
    r"hall|house|lot|parcel|garage|clubhouse|leasing office|office|pool|mail(room)?)?\s*[a-z0-9#&\-\. ]{0,4}$",
    re.I,
)


def _query(place: Place, mode: str = "area") -> str:
    area = place.overpass_area_id
    if mode == "area" and area:
        scope = f"area({area})->.a;"
        sel = "".join(f"nwr{f}(area.a);" for f in FILTERS)
    elif mode == "around":
        scope = ""
        sel = "".join(f"nwr{f}(around:{FALLBACK_RADIUS_M},{place.lat:.5f},{place.lon:.5f});" for f in FILTERS)
    else:
        scope = ""
        sel = "".join(f"nwr{f}({place.bbox});" for f in FILTERS)
    return f"[out:json][timeout:120];{scope}({sel});out tags center;"


GENERIC_SUFFIX = re.compile(r"^[a-z0-9#\-]{1,6}\s+(building|bldg|block|unit|phase|tower|hall|house|garage)$", re.I)


def _is_generic(name: str) -> bool:
    n = name.strip()
    return len(n) < 3 or bool(GENERIC_NAME.match(n)) or bool(GENERIC_SUFFIX.match(n)) or n.isdigit()


def _run(q: str) -> list[dict]:
    hit = _cache.get(q)
    if hit is not None:
        return hit
    last_err = None
    for endpoint in OVERPASS_ENDPOINTS:
        for attempt in range(2):
            try:
                r = SESSION.post(endpoint, data={"data": q}, timeout=150)
                if r.status_code == 200:
                    els = r.json().get("elements", [])
                    _cache.set(q, els)
                    return els
                last_err = f"HTTP {r.status_code} from {endpoint}"
                if r.status_code in (429, 504):
                    time.sleep(8 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001
                last_err = f"{endpoint}: {exc}"
                time.sleep(3)
    log.error("Overpass failed on all endpoints: %s", last_err)
    return []


def _flags(tags: dict) -> str:
    text = " ".join(str(v) for v in tags.values()).lower()
    flags = []
    if tags.get("amenity") == "social_facility" or any(h in text for h in SENIOR_HINTS):
        flags.append("senior/assisted")
    if any(h in text for h in STUDENT_HINTS):
        flags.append("student")
    if "public_housing" in text or tags.get("operator:type") == "government":
        flags.append("public-housing")
    return ", ".join(flags)


def _to_lead(el: dict, place: Place) -> Lead | None:
    tags = el.get("tags", {})
    name = tags.get("name", "").strip()
    if not name or _is_generic(name):
        return None
    lat = el.get("lat") or el.get("center", {}).get("lat")
    lon = el.get("lon") or el.get("center", {}).get("lon")
    website = tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
    phone = tags.get("phone") or tags.get("contact:phone") or ""
    email = tags.get("email") or tags.get("contact:email") or ""
    ptype = "apartments"
    if tags.get("building") == "residential":
        ptype = "multifamily residential"
    return Lead(
        name=name,
        city=tags.get("addr:city") or place.city,
        state=place.state,
        source=NAME,
        source_ref=f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
        street_number=tags.get("addr:housenumber", ""),
        street=tags.get("addr:street", ""),
        postcode=tags.get("addr:postcode", ""),
        phone=phone,
        email=email,
        website=website,
        operator=tags.get("operator", "") or tags.get("brand", ""),
        units=tags.get("building:flats", ""),
        levels=tags.get("building:levels", ""),
        property_type=ptype,
        flags=_flags(tags),
        lat=float(lat) if lat is not None else None,
        lon=float(lon) if lon is not None else None,
        notes=" ".join(tags.get("description", "").split())[:200],
    )


def fetch(place: Place) -> list[Lead]:
    els = _run(_query(place, "area" if place.overpass_area_id else "bbox"))
    if len(els) < MIN_AREA_HITS:
        log.info("[osm] %s, %s: only %d hits inside boundary; widening to %d m radius",
                 place.city, place.state, len(els), FALLBACK_RADIUS_M)
        seen = {(e["type"], e["id"]) for e in els}
        els = els + [e for e in _run(_query(place, "around")) if (e["type"], e["id"]) not in seen]
    leads: list[Lead] = []
    for el in els:
        lead = _to_lead(el, place)
        if lead:
            leads.append(lead)
    log.info("[osm] %s, %s: %d named apartment features", place.city, place.state, len(leads))
    return leads
