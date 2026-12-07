"""Enrichment: fill missing street addresses via reverse geocoding and
pull phone / email off the property's own website."""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .geocode import reverse
from .http import SESSION, DiskCache
from .models import Lead

log = logging.getLogger("killan.enrich")
_web_cache = DiskCache("websites")
# Separate session with a single retry: property sites are flaky and not worth waiting on.
from .http import make_session  # noqa: E402
_WEB = make_session(total_retries=1, backoff=0.5)

PHONE_RE = re.compile(r"(?:\+?1[\s.-]?)?\(?\b([2-9]\d{2})\)?[\s.-]?(\d{3})[\s.-]?(\d{4})\b")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BAD_EMAIL_HINTS = ("domain.com", "email@", "user@", "yourname", "name@", "example.", "sentry", "wixpress", "schema.org", ".png", ".jpg", ".svg", "noreply", "no-reply")


def fill_addresses(leads: list[Lead]) -> int:
    """Reverse-geocode leads lacking a street number. Returns count filled."""
    filled = 0
    todo = [l for l in leads if not l.has_street_address() and l.lat is not None]
    log.info("Reverse geocoding %d leads without a street address (~%ds)", len(todo), int(len(todo) * 1.05))
    for i, lead in enumerate(todo, 1):
        addr = reverse(lead.lat, lead.lon)
        if not addr:
            continue
        num = addr.get("house_number", "")
        road = addr.get("road", "")
        if road and not lead.street:
            lead.street = road
        if num and not lead.street_number:
            lead.street_number = num
        if not lead.postcode and addr.get("postcode"):
            lead.postcode = addr["postcode"]
        town = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("suburb")
        if town and lead.city != town and not lead.notes.startswith("geocoded locality"):
            lead.notes = (f"geocoded locality: {town}; " + lead.notes).strip("; ")
        if lead.has_street_address():
            filled += 1
            if "nominatim-reverse" not in lead.secondary_sources:
                lead.secondary_sources.append("nominatim-reverse")
        if i % 25 == 0:
            log.info("  reverse geocoded %d/%d", i, len(todo))
    return filled


def _plausible_phone(d: str) -> bool:
    """Reject placeholder numbers such as 333-333-3333, 555-555-5555, 123-456-7890."""
    d = re.sub(r"\D", "", d)[-10:]
    if len(d) != 10 or len(set(d)) <= 2 or d in ("1234567890", "0123456789"):
        return False
    return d[3:6] != "555" and d[:3] not in ("000", "111")


def _fmt(d: str) -> str:
    d = re.sub(r"\D", "", d)[-10:]
    return f"({d[:3]}) {d[3:6]}-{d[6:]}"


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
}
CONTACT_HINT = re.compile(r"contact|leasing|office|about|location|directions|tour", re.I)
JSONLD_TEL = re.compile(r'"telephone"\s*:\s*"([^"]{7,30})"')
ITEMPROP_TEL = re.compile(r'itemprop="telephone"[^>]*>([^<]{7,30})<|content="([^"]{7,30})"[^>]*itemprop="telephone"')
MAX_PAGES_PER_SITE = 3


def _fetch_html(url: str) -> str:
    """GET with hard caps: 8 s connect/read, 400 KB and 15 s total."""
    try:
        r = _WEB.get(url, timeout=(8, 8), stream=True, headers=HEADERS)
        if r.status_code != 200 or "html" not in r.headers.get("Content-Type", ""):
            r.close()
            return ""
        buf, deadline = bytearray(), time.monotonic() + 15
        for chunk in r.iter_content(16_384):
            buf += chunk
            if len(buf) >= 400_000 or time.monotonic() > deadline:
                break
        r.close()
        return buf.decode(r.encoding or "utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        log.debug("fetch failed %s: %s", url, exc)
        return ""


def _extract(html: str, result: dict) -> None:
    if not result["phone"]:
        # 1) tel: links  2) schema.org JSON-LD / microdata  3) visible text
        candidates = [m.group(1) for m in re.finditer(r'href="tel:([^"]+)"', html, re.I)]
        candidates += JSONLD_TEL.findall(html)
        candidates += [a or b for a, b in ITEMPROP_TEL.findall(html)]
        for c in candidates:
            if _plausible_phone(c):
                result["phone"] = _fmt(c)
                break
    if not result["phone"]:
        text = re.sub(r"<[^>]+>", " ", html)
        for m in PHONE_RE.finditer(text):
            cand = m.group(1) + m.group(2) + m.group(3)
            if _plausible_phone(cand):
                result["phone"] = _fmt(cand)
                break
    if not result["email"]:
        for e in EMAIL_RE.findall(html):
            if not any(h in e.lower() for h in BAD_EMAIL_HINTS):
                result["email"] = e
                break


def _contact_links(base: str, html: str) -> list[str]:
    from urllib.parse import urljoin, urlparse
    host = urlparse(base).netloc.lower().removeprefix("www.")
    seen, out = set(), []
    for m in re.finditer(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
        if not (CONTACT_HINT.search(href) or CONTACT_HINT.search(text)):
            continue
        full = urljoin(base, href)
        if urlparse(full).netloc.lower().removeprefix("www.") != host or full in seen or full.rstrip("/") == base.rstrip("/"):
            continue
        seen.add(full)
        out.append(full)
    # contact-ish URLs first
    out.sort(key=lambda u: ("contact" not in u.lower(), len(u)))
    return out[: MAX_PAGES_PER_SITE - 1]


def _scrape_site(url: str) -> dict:
    """Homepage, then up to two contact-style pages on the same site, until a phone is found."""
    hit = _web_cache.get(url)
    if hit is not None and (hit.get("phone") or hit.get("v") == 2):
        return hit
    result = {"phone": "", "email": "", "v": 2}
    html = _fetch_html(url)
    if html:
        _extract(html, result)
        if not result["phone"]:
            for link in _contact_links(url, html):
                page = _fetch_html(link)
                if page:
                    _extract(page, result)
                if result["phone"]:
                    break
    _web_cache.set(url, result)
    return result


def enrich_from_websites(leads: list[Lead], workers: int = 12) -> int:
    for l in leads:
        if l.phone and not _plausible_phone(l.phone):
            l.phone = ""
    todo = [l for l in leads if l.website and not l.phone]
    log.info("Scraping %d property websites for phone/email", len(todo))
    updated = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_scrape_site, l.website): l for l in todo}
        for fut in as_completed(futs):
            lead = futs[fut]
            info = fut.result()
            changed = False
            if info["phone"] and not lead.phone:
                lead.phone, changed = info["phone"], True
            if info["email"] and not lead.email:
                lead.email, changed = info["email"], True
            if changed:
                updated += 1
                if "website-scrape" not in lead.secondary_sources:
                    lead.secondary_sources.append("website-scrape")
    return updated
