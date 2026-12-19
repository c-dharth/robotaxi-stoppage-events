"""Field-level redaction audit of CPUC AV quarterly report tables.

For every template table an operator filed, each substantive field (column)
is classified by what a member of the public can actually see:

* public    - values are shown, none marked as redacted
* partial   - some values are marked REDACTED, others are shown
* redacted  - every non-empty value is marked REDACTED, or the column header
              itself has been replaced with the word "Redacted"
* withheld  - the whole table was replaced by a "Data set redacted" line
* empty     - the column has no values at all

Each table then gets one status: Public, Partially redacted, Fully redacted,
Whole table withheld, or No records.

Design choice: this module never writes record counts. Several filers claim
the *number* of rows in some tables (for example, stoppage events) as
confidential, so the audit reports only the structure of what is disclosed.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pandas as pd

from .catalog import ID_COLUMNS, TEMPLATE_TABLES

PLACEHOLDER = "data set redacted"
SCANNER = Path(__file__).resolve().parent / "csvscan"
SCANNER_SRC = Path(__file__).resolve().parent / "csvscan.c"


def ensure_scanner() -> Path:
    """Compile the C scanner on first use (or when its source changes)."""
    if not SCANNER.exists() or SCANNER.stat().st_mtime < SCANNER_SRC.stat().st_mtime:
        subprocess.run(["gcc", "-O3", "-o", str(SCANNER), str(SCANNER_SRC)], check=True)
    return SCANNER


def normalize_header(col: str) -> str:
    """Strip numbering prefixes like '(3) ' and pandas duplicate suffixes like '.1'."""
    col = re.sub(r"^\(\d+\)\s*", "", str(col)).strip()
    return re.sub(r"\.\d+$", "", col)


def scan_csv(path: str) -> tuple[bool, list[tuple[str, int, int]], int]:
    out = subprocess.run([str(ensure_scanner()), path], capture_output=True,
                         text=True, check=True, errors="replace").stdout.splitlines()
    placeholder = out[0].split("\t")[1] == "1"
    rows = int(out[2].split("\t")[1])
    cols = []
    for line in out[3:]:
        _, _, name, non_empty, redacted = line.split("\t")
        cols.append((normalize_header(name), int(non_empty), int(redacted)))
    return placeholder, cols, rows


FILLER = {"na", "n/a", "null", "none", "nan", "not applicable"}


def scan_excel(path: str, sheet: str) -> tuple[bool, list[tuple[str, int, int]], int]:
    df = pd.read_excel(path, sheet_name=sheet, dtype=str, engine="openpyxl")
    rows = len(df)
    df = df.dropna(how="all").fillna("").astype(str)
    placeholder = False
    if len(df) and df.iloc[0, 0].strip().lower() == PLACEHOLDER:
        placeholder = True
        df = df.iloc[1:]
    cols = []
    for i, c in enumerate(df.columns):
        v = df.iloc[:, i].str.strip()
        non_empty = v.ne("") & ~v.str.lower().isin(FILLER)
        red = v.str.upper().str.contains("REDACT", regex=False) & non_empty
        cols.append((normalize_header(c), int(non_empty.sum()), int(red.sum())))
    return placeholder, cols, rows


def audit_table(rows: pd.DataFrame) -> tuple[dict, list[dict]]:
    """Audit one logical table (all of its parts)."""
    stats: dict[str, list[int]] = {}
    placeholder = False
    residual = False
    row_structure_kept = False
    for _, r in rows.iterrows():
        sheet = r["sheet"] if isinstance(r["sheet"], str) else None
        ph, cols, n_rows = scan_excel(r["path"], sheet) if sheet else scan_csv(r["path"])
        placeholder |= ph
        # A withheld table that still has lines beyond its placeholder keeps one
        # line per record, which discloses the record count. Only the yes/no
        # fact is kept here; the count itself is discarded.
        if ph and n_rows > 1:
            row_structure_kept = True
        seen: dict[str, int] = {}
        for name, non_empty, red in cols:
            # Keep repeated headers (e.g. six columns all named "Redacted") distinct.
            k = seen.get(name, 0)
            seen[name] = k + 1
            name = name if k == 0 else f"{name} #{k + 1}"
            s = stats.setdefault(name, [0, 0])
            s[0] += non_empty
            s[1] += red
            if ph and name not in ID_COLUMNS and non_empty > 0:
                residual = True

    fields, any_values = [], False
    for name, (non_empty, red) in stats.items():
        if name in ID_COLUMNS:
            continue
        any_values |= non_empty > 0
        if name.lower().startswith("redacted"):
            status = "redacted"
        elif placeholder:
            status = "withheld"
        elif non_empty == 0:
            status = "empty"
        elif red == 0:
            status = "public"
        elif red == non_empty:
            status = "redacted"
        else:
            status = "partial"
        # For partly redacted fields, keep the share of values shown (a ratio,
        # never a count) so isolated stray rows can be told apart from a
        # redaction step that failed for most of the table.
        shown = (non_empty - red) / non_empty if status == "partial" else None
        fields.append({"field": name, "field_status": status, "share_shown": shown})

    statuses = [f["field_status"] for f in fields]
    if placeholder:
        table_status = "Whole table withheld"
    elif not any_values:
        table_status = "No records"
    elif all(s in {"redacted", "empty"} for s in statuses):
        table_status = "Fully redacted"
    elif any(s in {"redacted", "partial"} for s in statuses):
        table_status = "Partially redacted"
    else:
        table_status = "Public"

    summary = {
        "table_status": table_status,
        "n_fields": len(fields),
        "fields_public": statuses.count("public"),
        "fields_partial": statuses.count("partial"),
        "fields_redacted": statuses.count("redacted"),
        "fields_withheld": statuses.count("withheld"),
        "fields_empty": statuses.count("empty"),
        "header_names_redacted": sum(f["field"].lower().startswith("redacted") for f in fields),
        "residual_values_in_withheld_table": residual,
        "withheld_table_keeps_row_lines": row_structure_kept,
        "disguised_excel_file": bool(rows["disguised_excel"].any()),
    }
    return summary, fields


def run_audit(catalog: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Audit every template table in the catalog."""
    keys = ["program", "quarter", "operator", "service", "table"]
    template = catalog[catalog["table"].isin(TEMPLATE_TABLES)]
    tables, fields = [], []
    for key, rows in template.groupby(keys, sort=True):
        summary, field_rows = audit_table(rows)
        base = dict(zip(keys, key))
        tables.append({**base, **summary, "n_files": len(rows)})
        fields.extend({**base, **f} for f in field_rows)
    return pd.DataFrame(tables), pd.DataFrame(fields)
