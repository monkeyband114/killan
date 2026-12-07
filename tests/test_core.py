from killan.dedupe import dedupe, norm_name, norm_street
from killan.models import Lead
from killan.pipeline import select_balanced
from killan.sources.osm import _is_generic


def L(name, num="", street="", lat=None, lon=None, **kw):
    return Lead(name=name, city="Mesa", state="AZ", source=kw.pop("source", "osm"),
                street_number=num, street=street, lat=lat, lon=lon, **kw)


def test_norms():
    assert norm_name("The Oaks at Riverside Apartments") == "oaks riverside"
    assert norm_street("100", "North Main Street") == "100 n main st"


def test_dedupe_by_address_merges_fields():
    a = L("Oaks", "100", "Main St", 33.4, -111.8, website="https://x.com")
    b = L("The Oaks Apartments", "100", "Main Street", 33.4, -111.8, phone="555", source="google", source_ref="g1")
    out = dedupe([a, b])
    assert len(out) == 1
    assert out[0].website == "https://x.com" and out[0].phone == "555"
    assert "google:g1" in out[0].secondary_sources


def test_dedupe_by_name_proximity():
    a = L("Sunset Villas", lat=33.4000, lon=-111.8000)
    b = L("Sunset Villas Apartments", lat=33.4005, lon=-111.8005)   # ~70 m apart
    c = L("Sunset Villas", lat=33.5, lon=-111.9)                     # far away -> distinct
    assert len(dedupe([a, b, c])) == 2


def test_select_balanced_round_robin():
    leads = []
    for city, n in (("A", 10), ("B", 2), ("C", 10)):
        for i in range(n):
            l = L(f"{city}{i}", "1", "St", 1.0, 1.0)
            l._market = city
            leads.append(l)
    out = select_balanced(leads, 9)
    markets = [l._market for l in out]
    assert len(out) == 9 and markets.count("B") == 2 and markets.count("A") >= 3 and markets.count("C") >= 3
    assert out[0].lead_id == "KL-0001"


def test_generic_names():
    assert _is_generic("Building 4") and _is_generic("Bldg C") and not _is_generic("Park at Northgate")
