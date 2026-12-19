"""Which tables each operator's confidentiality declaration covers.

Operators file a declaration under CPUC General Order 66-D listing the data
they ask the Commission to keep confidential. This module extracts, for each
declaration, which template tables it names. It only records whether a table
is named, which is enough to compare what was claimed with what was published.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pandas as pd

from .catalog import TEMPLATE_TABLES, classify_operator, parse_archive

# How each table is named inside the declarations.
TABLE_PATTERNS = {
    "Trips": r"trip[\s-]*level",
    "Month-Level": r"month[\s-]*level",
    "Monthly Tract": r"monthly[\s-]*tract",
    "Incidents-Complaints": r"incidents?[\s-]*complaints",
    "Incidents-Location": r"incidents?[\s-]*location",
    "Stoppage-Incident": r"stoppage[\s-]*incident",
    "Stoppage-Fleet": r"stoppage[\s-]*fleet",
    "Chargers": r"\bchargers\b",
    "Charging-Sessions": r"charging[\s-]*sessions",
}


def _pdf_text(path: Path) -> str:
    """Text in both reading order and layout order (tables wrap words differently)."""
    parts = []
    for args in (["pdftotext"], ["pdftotext", "-layout"]):
        parts.append(subprocess.run(args + [str(path), "-"], capture_output=True,
                                    text=True, check=True).stdout)
    return re.sub(r"\s+", " ", " ".join(parts)).lower()


def find_declarations(raw_dir: Path) -> pd.DataFrame:
    rows = []
    for archive_dir in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        program, quarter = parse_archive(archive_dir.name)
        for pdf in sorted(archive_dir.rglob("*.pdf")):
            name = pdf.name.lower()
            if "confidential" not in name and "conf dec" not in name:
                continue
            text = _pdf_text(pdf)
            if len(text) < 2000:          # cover page without the attachment
                continue
            rel = pdf.relative_to(archive_dir).parts
            operator = classify_operator(rel[1:] if len(rel) > 1 else rel, program)
            row = {"program": program, "quarter": quarter, "operator": operator,
                   "declaration": pdf.name,
                   "claims_row_count": bool(re.search(r"number of\s+rows", text))}
            for table in TEMPLATE_TABLES:
                row[f"claims_{table}"] = bool(re.search(TABLE_PATTERNS[table], text))
            rows.append(row)
    df = pd.DataFrame(rows)
    # One filing can ship its declaration in more than one PDF (a cover
    # declaration plus Attachment A); combine them into one row per filing.
    keys = ["program", "quarter", "operator"]
    flags = [c for c in df.columns if c.startswith("claims_")]
    out = df.groupby(keys, as_index=False).agg(
        {**{c: "any" for c in flags}, "declaration": lambda s: " | ".join(sorted(s))})
    return out
