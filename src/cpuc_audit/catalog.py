"""Catalog every data table inside the CPUC AV quarterly report archives.

Each CPUC archive bundles one program (Deployment or Pilot) for one quarter.
Inside it, each operator files one or more reports (Driverless and/or
Drivered service), and each report is split into template tables (Trips,
Month-Level, Stoppage-Incident, ...), sometimes across several CSV parts or
Excel sheets. This module turns that folder tree into a flat table of
records: one row per (archive, operator, service, table type, part).

The folder naming is inconsistent across quarters and operators, so every
mapping rule below is explicit and unit-tested.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

import pandas as pd

# The nine tables in the template adopted by CPUC Decision 24-11-002.
TEMPLATE_TABLES = [
    "Trips",
    "Month-Level",
    "Monthly Tract",
    "Incidents-Complaints",
    "Incidents-Location",
    "Stoppage-Incident",
    "Stoppage-Fleet",
    "Chargers",
    "Charging-Sessions",
]

# Columns that identify a record rather than describe it. They are never
# redacted and are excluded from field counts.
ID_COLUMNS = {"TCPID", "Year", "Quarter", "Month"}

OPERATOR_ALIASES = {
    "waymo": "Waymo",
    "zoox": "Zoox",
    "weride": "WeRide",
    "aurora": "Aurora",
    "nuro": "Nuro",
    "tensor": "Tensor (fka AutoX)",
    "autox": "Tensor (fka AutoX)",
}


@dataclass(frozen=True)
class TableFile:
    archive: str
    program: str          # Deployment | Pilot
    quarter: str          # e.g. 2025Q3
    operator: str
    service: str          # Driverless | Drivered | Unspecified
    table: str            # one of TEMPLATE_TABLES, or Legacy / Notes / Cover / Other
    path: str
    sheet: str | None     # Excel sheet name, None for CSV
    disguised_excel: bool = False   # file named .csv that is really an Excel workbook


def parse_archive(name: str) -> tuple[str, str]:
    """Return (program, quarter) from an archive folder name.

    >>> parse_archive("df328511-AV_Pilot_-_2025_Q1")
    ('Pilot', '2025Q1')
    >>> parse_archive("Waymo_Deployment_2026Q2_3")
    ('Deployment', '2026Q2')
    """
    program = "Pilot" if "pilot" in name.lower() else "Deployment"
    m = re.search(r"(20\d\d)[\s_-]*Q([1-4])", name, flags=re.I)
    if not m:
        raise ValueError(f"No quarter found in archive name: {name!r}")
    return program, f"{m.group(1)}Q{m.group(2)}"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def classify_table(name: str) -> str:
    """Map a file or sheet name to a template table type."""
    n = _norm(name)
    rules = [
        ("referencekey", "Notes"),
        ("monthlytract", "Monthly Tract"),
        ("incidentscomplaints", "Incidents-Complaints"),
        ("incidentslocation", "Incidents-Location"),
        ("stoppageincident", "Stoppage-Incident"),
        ("stoppagefleet", "Stoppage-Fleet"),
        ("chargingsessions", "Charging-Sessions"),
        ("chargers", "Chargers"),
        ("triplevel", "Trips"),
        ("prevcheck", "Other"),
        ("cover", "Cover"),
        ("fleetwide", "Legacy"),
        ("pervehicle", "Legacy"),
        ("pertrip", "Legacy"),
        ("pilotprogramreport", "Legacy"),
        ("vehicleoccupancy", "Legacy"),
        ("externalpassengers", "Legacy"),
        ("master", "Legacy"),
    ]
    for key, table in rules:
        if key in n:
            return table
    if re.search(r"avtrips|trips(part|pilot|deployment|$)", n):
        return "Trips"
    if re.search(r"month(level|part|pilot|deployment)", n):
        return "Month-Level"
    if re.search(r"q[1-4]\s*20\d\d", name.lower()):   # legacy sheets named after the quarter
        return "Legacy"
    return "Other"


def classify_service(path_text: str) -> str:
    t = path_text.lower()
    if "driverless" in t:
        return "Driverless"
    if "drivered" in t:
        return "Drivered"
    return "Unspecified"


def classify_operator(rel_parts: tuple[str, ...], program: str) -> str:
    if program == "Deployment":
        return "Waymo"
    for part in rel_parts:
        key = _norm(part)
        for alias, operator in OPERATOR_ALIASES.items():
            if key.startswith(alias):
                return operator
    return "Unknown"


def is_excel_bytes(path: Path) -> bool:
    """True if the file starts with the ZIP signature used by .xlsx workbooks."""
    with open(path, "rb") as fh:
        return fh.read(2) == b"PK"


def build_catalog(raw_dir: Path) -> pd.DataFrame:
    """Walk every extracted archive under raw_dir and catalog its data tables."""
    records: list[TableFile] = []
    for archive_dir in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        program, quarter = parse_archive(archive_dir.name)
        for f in sorted(archive_dir.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in {".csv", ".xlsx"}:
                continue
            rel = f.relative_to(archive_dir).parts
            operator = classify_operator(rel[1:] if len(rel) > 1 else rel, program)
            disguised = f.suffix.lower() == ".csv" and is_excel_bytes(f)
            if f.suffix.lower() == ".csv" and not disguised:
                records.append(
                    TableFile(archive_dir.name, program, quarter, operator,
                              classify_service("/".join(rel)), classify_table(f.stem),
                              str(f), None)
                )
            else:
                for sheet in pd.ExcelFile(f, engine="openpyxl").sheet_names:
                    service = classify_service(sheet)
                    if service == "Unspecified":
                        service = classify_service("/".join(rel))
                    # A disguised workbook is named after its table; its sheet is not.
                    table = classify_table(f.stem if disguised else sheet)
                    records.append(
                        TableFile(archive_dir.name, program, quarter, operator, service,
                                  table, str(f), sheet, disguised)
                    )
    return pd.DataFrame([asdict(r) for r in records])
