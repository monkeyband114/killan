# Killan — Apartment Complex Lead Scraper

Builds a de-duplicated, address-verified lead list of apartment complexes across a set of
target markets and writes it to CSV, XLSX (with clickable links and a per-market summary
sheet) and JSON.

## Quick start

```powershell
pip install -r requirements.txt
python -m killan run --target 400
```

Outputs land in `output/leads.csv`, `output/leads.xlsx`, `output/leads.json`.

## What each lead contains

| Column | Notes |
| --- | --- |
| Lead ID | `KL-0001` … stable within a run |
| Property Name | as named by the source |
| Link | the property's own website when known, otherwise a Google Maps pin for the exact coordinates |
| Street #, Street, Full Address, City, State, ZIP | street number is always present unless `--allow-no-address` is used |
| Phone, Email | from source tags or scraped off the property's website (`tel:` links, mailto patterns) |
| Website, Operator / Mgmt, Units, Floors | when the source has them |
| Type, Flags | flags call out `senior/assisted`, `student`, `public-housing` so they can be filtered |
| Lat, Lon, Google Maps | coordinates and a map link |
| Source, Source Record, Also Seen In | provenance: which source produced the record and which others confirmed or enriched it |

## Sources

| Source | Key needed | Notes |
| --- | --- | --- |
| `osm` (OpenStreetMap via Overpass) | none | Default. Pulls every named feature tagged `building=apartments`, `residential=apartments`, `building:flats`, etc. inside the city boundary; widens to a 12 km radius for small census-designated places such as Spring, TX. |
| `google` (Google Places Text Search) | `GOOGLE_PLACES_API_KEY` | Adds phone, website and formatted address; type-filtered to `apartment_complex`. |
| `yelp` (Yelp Fusion) | `YELP_API_KEY` | Category `apartments`. |

Set a key as an environment variable and the source is picked up automatically:

```powershell
$env:GOOGLE_PLACES_API_KEY = "..."
python -m killan sources     # shows what is configured
python -m killan run --target 400
```

Apartments.com, Rent.com, Zumper, ApartmentFinder, ApartmentGuide and ForRent all return
HTTP 403 to non-browser clients, so they are deliberately not sources here.

## Pipeline

1. **Geocode** each market with Nominatim to get its OSM boundary (cached on disk).
2. **Collect** from every configured source.
3. **De-duplicate** across sources: same normalized street address, or same normalized name
   within 120 m. Richer records win; others merge their fields in and are listed under
   "Also Seen In".
4. **Enrich**: leads missing a street number are reverse-geocoded (Nominatim, 1 req/s, cached);
   leads with a website get phone/email scraped from the homepage (8 threads, cached).
5. **Select**: round-robin across markets so no city dominates, best-scored leads first
   (has address > has website > has phone > not senior/student > has unit count).

Every network response is cached under `cache/`, so re-runs are fast and polite. Delete the
folder to force a fresh pull.

## Phone number coverage

Phones come from three places, in order: source tags, the property's own website (homepage,
then up to two contact-style pages, reading `tel:` links, schema.org `telephone` fields and
visible text; placeholder numbers such as 333-333-3333 are rejected), and optional API sources.

Without an API key only properties that publish a website can yield a phone. For a phone on
nearly every lead, set a Google Places key (the monthly free tier covers thousands of lookups):

```powershell
$env:GOOGLE_PLACES_API_KEY = "AIza..."
python -m killan run --target 800 --require-phone
```

`--require-phone` delivers only leads that have a number and reports the shortfall instead of
padding the list.

## CLI

```
python -m killan run [--target N] [--markets "City, ST" ...] [--sources osm google yelp]
                     [--out output/leads] [--no-web] [--allow-no-address] [--require-phone] [-v]
python -m killan markets
python -m killan sources
```

Markets are configured in `killan/config.py`.
