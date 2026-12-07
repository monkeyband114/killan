"""Lead data model."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

FIELD_ORDER = [
    "lead_id", "name", "link", "street_number", "street", "address", "city", "state",
    "postcode", "phone", "email", "website", "operator", "units", "levels",
    "property_type", "flags", "lat", "lon", "google_maps_link", "source",
    "source_ref", "secondary_sources", "notes",
]


@dataclass
class Lead:
    name: str
    city: str
    state: str
    source: str
    source_ref: str = ""
    street_number: str = ""
    street: str = ""
    postcode: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    operator: str = ""
    units: str = ""
    levels: str = ""
    property_type: str = "apartments"
    flags: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    notes: str = ""
    secondary_sources: list[str] = field(default_factory=list)
    lead_id: str = ""

    # ---- derived -------------------------------------------------------
    @property
    def address(self) -> str:
        parts = [p for p in (f"{self.street_number} {self.street}".strip(),) if p]
        tail = f"{self.city}, {self.state}"
        if self.postcode:
            tail += f" {self.postcode}"
        return ", ".join(parts + [tail])

    @property
    def google_maps_link(self) -> str:
        if self.lat is not None and self.lon is not None:
            return f"https://www.google.com/maps/search/?api=1&query={self.lat:.6f},{self.lon:.6f}"
        from urllib.parse import quote_plus
        return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(f"{self.name} {self.address}")

    @property
    def link(self) -> str:
        """Primary link: the property's own website when known, else a map pin."""
        return self.website or self.google_maps_link

    def has_street_address(self) -> bool:
        return bool(self.street_number and self.street)

    def to_row(self) -> dict:
        d = asdict(self)
        d["address"] = self.address
        d["google_maps_link"] = self.google_maps_link
        d["link"] = self.link
        d["secondary_sources"] = "; ".join(self.secondary_sources)
        return {k: d.get(k, "") for k in FIELD_ORDER}
