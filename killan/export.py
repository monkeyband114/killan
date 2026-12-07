"""CSV / XLSX / JSON writers."""
from __future__ import annotations

import csv
import json
import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import FIELD_ORDER, Lead

HEADERS = {
    "lead_id": "Lead ID", "name": "Property Name", "link": "Link", "street_number": "Street #",
    "street": "Street", "address": "Full Address", "city": "City", "state": "State",
    "postcode": "ZIP", "phone": "Phone", "email": "Email", "website": "Website",
    "operator": "Operator / Mgmt", "units": "Units", "levels": "Floors", "property_type": "Type",
    "flags": "Flags", "lat": "Lat", "lon": "Lon", "google_maps_link": "Google Maps",
    "source": "Source", "source_ref": "Source Record", "secondary_sources": "Also Seen In",
    "notes": "Notes",
}


def write_csv(leads: list[Lead], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELD_ORDER)
        w.writerow(HEADERS)
        for l in leads:
            w.writerow(l.to_row())


def write_json(leads: list[Lead], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([l.to_row() for l in leads], fh, indent=2)


def write_xlsx(leads: list[Lead], path: str, stats=None) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append([HEADERS[k] for k in FIELD_ORDER])
    head_fill = PatternFill("solid", fgColor="1F3A5F")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(vertical="center")
    link_cols = {FIELD_ORDER.index(k) + 1 for k in ("link", "website", "google_maps_link", "source_ref")}
    for l in leads:
        row = l.to_row()
        ws.append([row[k] for k in FIELD_ORDER])
        r = ws.max_row
        for ci in link_cols:
            cell = ws.cell(row=r, column=ci)
            if cell.value and str(cell.value).startswith("http"):
                cell.hyperlink = str(cell.value)
                cell.font = Font(color="0563C1", underline="single")
    widths = {"name": 38, "link": 48, "address": 44, "street": 26, "website": 40, "google_maps_link": 48,
              "source_ref": 42, "notes": 40, "phone": 16, "email": 28, "operator": 24, "flags": 18}
    for i, k in enumerate(FIELD_ORDER, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(k, 12)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    # Summary sheet
    s = wb.create_sheet("Summary")
    s.append(["Market", "Leads delivered", "Raw candidates found"])
    for c in s[1]:
        c.font = Font(bold=True)
    if stats:
        for m in sorted(set(stats.per_market_raw) | set(stats.per_market_final)):
            s.append([m, stats.per_market_final.get(m, 0), stats.per_market_raw.get(m, 0)])
        s.append([])
        s.append(["Total delivered", stats.selected])
        s.append(["Unique after de-dup", stats.after_dedupe])
        s.append(["Addresses filled by reverse geocoding", stats.addresses_filled])
        s.append(["Contacts pulled from property websites", stats.websites_enriched])
        s.append(["Sources", ", ".join(stats.sources_used)])
    s.column_dimensions["A"].width = 40
    s.column_dimensions["B"].width = 18
    s.column_dimensions["C"].width = 22
    wb.save(path)
