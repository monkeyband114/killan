"""Static configuration: target markets and tunables."""
from __future__ import annotations

# (city, state) pairs. Duplicates in the original brief collapsed; typos fixed
# ("Glendel" -> Glendale, "Hunstville" -> Huntsville).
MARKETS: list[tuple[str, str]] = [
    ("Jacksonville", "FL"),
    ("Hollywood", "FL"),
    ("Tucson", "AZ"),
    ("Raleigh", "NC"),
    ("Clarksville", "TN"),
    ("Glendale", "AZ"),
    ("Charlotte", "NC"),
    ("Pittsburgh", "PA"),
    ("Springfield", "MO"),
    ("Spring", "TX"),
    ("Birmingham", "AL"),
    ("Huntsville", "AL"),
    ("Mesa", "AZ"),
]

DEFAULT_TARGET = 400
USER_AGENT = "killan-leads/1.0 (apartment lead research; contact via project owner)"

# Nominatim usage policy: max 1 request / second.
NOMINATIM_MIN_INTERVAL = 1.05
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

CACHE_DIR = "cache"
OUTPUT_DIR = "output"
