"""Cross-source de-duplication by normalized name/address and geographic proximity."""
from __future__ import annotations

import math
import re

from .models import Lead

_STOP = {"the", "at", "of", "apartments", "apartment", "apts", "apt", "homes", "community",
         "residences", "luxury", "living", "llc", "inc", "phase", "i", "ii", "iii"}
_ABBR = {"street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
         "lane": "ln", "court": "ct", "circle": "cir", "place": "pl", "parkway": "pkwy",
         "terrace": "ter", "trail": "trl", "highway": "hwy", "north": "n", "south": "s",
         "east": "e", "west": "w"}


def norm_name(s: str) -> str:
    toks = re.sub(r"[^a-z0-9 ]", " ", s.lower()).split()
    return " ".join(t for t in toks if t not in _STOP)


def norm_street(num: str, street: str) -> str:
    toks = re.sub(r"[^a-z0-9 ]", " ", street.lower()).split()
    toks = [_ABBR.get(t, t) for t in toks]
    return f"{num.strip()} {' '.join(toks)}".strip()


def _dist_m(a: Lead, b: Lead) -> float:
    if None in (a.lat, a.lon, b.lat, b.lon):
        return math.inf
    r = 6371000.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dphi = p2 - p1
    dl = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _merge(keep: Lead, other: Lead) -> None:
    for f in ("street_number", "street", "postcode", "phone", "email", "website", "operator",
              "units", "levels", "flags", "notes"):
        if not getattr(keep, f) and getattr(other, f):
            setattr(keep, f, getattr(other, f))
    if keep.lat is None and other.lat is not None:
        keep.lat, keep.lon = other.lat, other.lon
    tag = f"{other.source}:{other.source_ref}" if other.source_ref else other.source
    if other.source != keep.source and tag not in keep.secondary_sources:
        keep.secondary_sources.append(tag)


def dedupe(leads: list[Lead], radius_m: float = 120.0) -> list[Lead]:
    """Merge leads that share a normalized address, or share a normalized name within
    `radius_m` metres. Richer records (more populated fields) are kept as the primary."""
    def richness(l: Lead) -> int:
        return sum(bool(getattr(l, f)) for f in ("street_number", "street", "website", "phone", "postcode", "units"))

    leads = sorted(leads, key=richness, reverse=True)
    kept: list[Lead] = []
    by_addr: dict[str, Lead] = {}
    by_name: dict[str, list[Lead]] = {}

    for l in leads:
        akey = ""
        if l.has_street_address():
            akey = f"{l.state}|{norm_street(l.street_number, l.street)}"
        nkey = f"{l.state}|{norm_name(l.name)}"

        target = by_addr.get(akey) if akey else None
        if target is None and nkey.split("|", 1)[1]:
            for cand in by_name.get(nkey, []):
                if _dist_m(cand, l) <= radius_m or (not cand.has_street_address() and not l.has_street_address() and _dist_m(cand, l) <= 400):
                    target = cand
                    break
        if target is not None:
            _merge(target, l)
            continue

        kept.append(l)
        if akey:
            by_addr[akey] = l
        by_name.setdefault(nkey, []).append(l)
    return kept
