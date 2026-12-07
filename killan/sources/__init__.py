"""Lead sources. Each exposes `fetch(place) -> list[Lead]` and an `available()` check."""
from . import osm, google_places, yelp  # noqa: F401

REGISTRY = {
    "osm": osm,
    "google": google_places,
    "yelp": yelp,
}
