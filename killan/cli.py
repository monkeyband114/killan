"""Command line interface.

    python -m killan run --target 400
    python -m killan run --target 50 --markets "Mesa, AZ" "Tucson, AZ" --no-web
    python -m killan markets
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time

from . import __version__
from .config import DEFAULT_TARGET, MARKETS, OUTPUT_DIR
from .export import write_csv, write_json, write_xlsx
from .pipeline import run
from .sources import REGISTRY


def _parse_markets(values: list[str] | None) -> list[tuple[str, str]]:
    if not values:
        return MARKETS
    out = []
    for v in values:
        city, _, state = v.rpartition(",")
        if not city:
            raise SystemExit(f"bad market '{v}': expected 'City, ST'")
        out.append((city.strip(), state.strip().upper()))
    return out


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="killan", description="Apartment complex lead scraper")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="collect leads and write CSV/XLSX/JSON")
    r.add_argument("--target", type=int, default=DEFAULT_TARGET, help="number of leads to deliver")
    r.add_argument("--markets", nargs="*", help='override markets, e.g. "Mesa, AZ" "Tucson, AZ"')
    r.add_argument("--sources", nargs="*", choices=sorted(REGISTRY), help="restrict sources (default: all configured)")
    r.add_argument("--out", default=os.path.join(OUTPUT_DIR, "leads"), help="output path stem (no extension)")
    r.add_argument("--no-web", action="store_true", help="skip scraping property websites for phone/email")
    r.add_argument("--allow-no-address", action="store_true", help="allow leads without a street number")
    r.add_argument("--require-phone", action="store_true", help="deliver only leads that have a phone number")
    r.add_argument("-v", "--verbose", action="store_true")

    sub.add_parser("markets", help="list configured markets")
    sub.add_parser("sources", help="show which sources are configured")

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if getattr(a, "verbose", False) else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("urllib3").setLevel(logging.ERROR)

    if a.cmd == "markets":
        for c, s in MARKETS:
            print(f"{c}, {s}")
        return
    if a.cmd == "sources":
        for n, mod in REGISTRY.items():
            print(f"{n:8s} {'configured' if mod.available() else 'needs API key'}")
        return

    t0 = time.time()
    leads, stats = run(target=a.target, markets=_parse_markets(a.markets), sources=a.sources,
                       enrich_web=not a.no_web, require_address=not a.allow_no_address,
                       require_phone=a.require_phone)
    write_csv(leads, a.out + ".csv")
    write_xlsx(leads, a.out + ".xlsx", stats)
    write_json(leads, a.out + ".json")

    print()
    print(f"Delivered {stats.selected} leads in {time.time() - t0:.0f}s "
          f"(raw {stats.raw_total}, unique {stats.after_dedupe}, "
          f"addresses geocoded {stats.addresses_filled}, web contacts {stats.websites_enriched})")
    print(f"{'Market':<22}{'delivered':>10}{'candidates':>12}")
    for m in sorted(set(stats.per_market_raw) | set(stats.per_market_final)):
        print(f"{m:<22}{stats.per_market_final.get(m, 0):>10}{stats.per_market_raw.get(m, 0):>12}")
    with_addr = sum(l.has_street_address() for l in leads)
    print(f"\nwith street address: {with_addr}/{len(leads)}   with website: {sum(bool(l.website) for l in leads)}   "
          f"with phone: {sum(bool(l.phone) for l in leads)}")
    print(f"\nwrote {a.out}.csv  {a.out}.xlsx  {a.out}.json")
    if stats.selected < a.target:
        print(f"WARNING: only {stats.selected}/{a.target} leads met the criteria; "
              f"add a GOOGLE_PLACES_API_KEY (phone for nearly every property) or drop --require-phone.", file=sys.stderr)
