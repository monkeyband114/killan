"""Orchestration: markets -> sources -> dedupe -> enrich -> balanced selection."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .config import MARKETS
from .dedupe import dedupe
from .enrich import enrich_from_websites, fill_addresses
from .geocode import lookup_city
from .models import Lead
from .sources import REGISTRY

log = logging.getLogger("killan.pipeline")


@dataclass
class RunStats:
    per_market_raw: dict[str, int] = field(default_factory=dict)
    per_market_final: dict[str, int] = field(default_factory=dict)
    sources_used: list[str] = field(default_factory=list)
    raw_total: int = 0
    after_dedupe: int = 0
    addresses_filled: int = 0
    websites_enriched: int = 0
    selected: int = 0


def collect(markets=MARKETS, sources: list[str] | None = None, stats: RunStats | None = None) -> list[Lead]:
    stats = stats or RunStats()
    active = [n for n, mod in REGISTRY.items() if (sources is None or n in sources) and mod.available()]
    if sources:
        for n in sources:
            if n in REGISTRY and not REGISTRY[n].available():
                log.warning("source '%s' requested but not configured (missing API key); skipping", n)
    stats.sources_used = active
    log.info("Active sources: %s", ", ".join(active))

    all_leads: list[Lead] = []
    for city, state in markets:
        place = lookup_city(city, state)
        if not place:
            log.error("Could not geocode %s, %s - skipping", city, state)
            continue
        market_leads: list[Lead] = []
        for n in active:
            try:
                market_leads.extend(REGISTRY[n].fetch(place))
            except Exception as exc:  # noqa: BLE001
                log.exception("source %s failed for %s, %s: %s", n, city, state, exc)
        for l in market_leads:
            # pin the market so selection quotas are stable even if addr:city differs
            l.notes = l.notes
            l._market = f"{city}, {state}"  # type: ignore[attr-defined]
        stats.per_market_raw[f"{city}, {state}"] = len(market_leads)
        all_leads.extend(market_leads)
    stats.raw_total = len(all_leads)
    return all_leads


def _market_of(l: Lead) -> str:
    return getattr(l, "_market", f"{l.city}, {l.state}")


def _score(l: Lead) -> tuple:
    """Higher is better: real address, website, phone, units, not senior/student."""
    return (
        l.has_street_address(),
        bool(l.website),
        bool(l.phone),
        "senior/assisted" not in l.flags and "student" not in l.flags,
        bool(l.units),
        bool(l.postcode),
    )


def select_balanced(leads: list[Lead], target: int, require_address: bool = True,
                    require_phone: bool = False) -> list[Lead]:
    """Round-robin across markets so no city dominates; best-scored leads first."""
    buckets: dict[str, list[Lead]] = {}
    for l in leads:
        if require_address and not l.has_street_address():
            continue
        if require_phone and not l.phone:
            continue
        buckets.setdefault(_market_of(l), []).append(l)
    for b in buckets.values():
        b.sort(key=_score, reverse=True)
    chosen: list[Lead] = []
    order = sorted(buckets)  # deterministic
    idx = {m: 0 for m in order}
    while len(chosen) < target:
        progressed = False
        for m in order:
            if len(chosen) >= target:
                break
            i = idx[m]
            if i < len(buckets[m]):
                chosen.append(buckets[m][i])
                idx[m] = i + 1
                progressed = True
        if not progressed:
            break
    chosen.sort(key=lambda l: (_market_of(l), l.name.lower()))
    for n, l in enumerate(chosen, 1):
        l.lead_id = f"KL-{n:04d}"
    return chosen


def run(target: int, markets=MARKETS, sources: list[str] | None = None, enrich_web: bool = True,
        require_address: bool = True, overfetch: float = 1.6,
        require_phone: bool = False) -> tuple[list[Lead], RunStats]:
    stats = RunStats()
    raw = collect(markets, sources, stats)
    leads = dedupe(raw)
    stats.after_dedupe = len(leads)
    log.info("Raw %d -> %d after de-duplication", stats.raw_total, len(leads))

    if enrich_web:
        # Phone discovery runs over every candidate with a website so phone-bearing
        # leads can float to the top of selection.
        stats.websites_enriched = enrich_from_websites(leads)

    # Only reverse-geocode as many as we plausibly need (balanced across markets),
    # to respect Nominatim's 1 req/s policy.
    pre = select_balanced(leads, int(target * overfetch), require_address=False, require_phone=require_phone)
    stats.addresses_filled = fill_addresses(pre)

    final = select_balanced(pre, target, require_address=require_address, require_phone=require_phone)
    if len(final) < target and require_address and not require_phone:
        # Backfill with address-less leads (still carry map pins) so the quota is met.
        have = {id(l) for l in final}
        extra = [l for l in select_balanced(pre, target, require_address=False) if id(l) not in have]
        final.extend(extra[: target - len(final)])
        final.sort(key=lambda l: (_market_of(l), l.name.lower()))
        for n, l in enumerate(final, 1):
            l.lead_id = f"KL-{n:04d}"
    for l in final:
        stats.per_market_final[_market_of(l)] = stats.per_market_final.get(_market_of(l), 0) + 1
    stats.selected = len(final)
    return final, stats
