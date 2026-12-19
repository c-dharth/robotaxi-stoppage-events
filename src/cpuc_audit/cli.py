"""Run the full audit: catalog -> field audit -> claims -> exposure -> findings.

    python -m cpuc_audit.cli --raw data/raw --out outputs
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .analysis import (field_disclosure, headline_numbers, integrity_flags,
                       redaction_regressions, report_table)
from .audit import run_audit
from .catalog import build_catalog
from .claims import find_declarations
from .exposure import load_month_level, quarterly_volume


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--out", type=Path, default=Path("outputs"))
    p.add_argument("--reuse-audit", action="store_true",
                   help="reuse table_audit.csv / field_audit.csv from a previous run")
    a = p.parse_args()
    tables = a.out / "tables"
    tables.mkdir(parents=True, exist_ok=True)

    catalog = build_catalog(a.raw)
    print(f"catalog: {len(catalog)} table files/sheets")
    if a.reuse_audit:
        import pandas as pd
        audit = pd.read_csv(tables / "table_audit.csv")
        fields = pd.read_csv(tables / "field_audit.csv")
    else:
        audit, fields = run_audit(catalog)
    print(f"audit: {len(audit)} template tables, {len(fields)} field records")
    claims = find_declarations(a.raw)
    month = load_month_level(catalog)
    volume = quarterly_volume(month)
    reports = report_table(audit, volume)
    disclosure = field_disclosure(audit, fields)
    regressions = redaction_regressions(audit, fields)
    flags = integrity_flags(audit, regressions)
    headline = headline_numbers(reports, disclosure, audit, flags, month)
    headline["claims"] = {
        "n_filings_with_declaration": int(len(claims)),
        "n_claiming_stoppage_incident": int(claims["claims_Stoppage-Incident"].sum()),
        "n_claiming_stoppage_fleet": int(claims["claims_Stoppage-Fleet"].sum()),
        "n_claiming_row_count": int(claims["claims_row_count"].sum()),
        "n_claiming_month_level": int(claims["claims_Month-Level"].sum()),
    }
    # An archive folder with no files means the download could not be extracted.
    headline["archives_unreadable"] = sorted(
        d.name for d in a.raw.iterdir()
        if d.is_dir() and not any(f.is_file() for f in d.rglob("*"))
    )

    # Paths are machine-specific, so the published inventory keeps file names only.
    inv = catalog.assign(file=catalog["path"].map(lambda s: Path(s).name)).drop(columns="path")
    inv.to_csv(tables / "file_inventory.csv", index=False)
    audit.to_csv(tables / "table_audit.csv", index=False)
    fields.to_csv(tables / "field_audit.csv", index=False)
    claims.to_csv(tables / "confidentiality_claims.csv", index=False)
    month.drop(columns="date").to_csv(tables / "monthly_volume.csv", index=False)
    reports.to_csv(tables / "report_summary.csv", index=False)
    disclosure.to_csv(tables / "field_disclosure_by_table.csv", index=False)
    flags.to_csv(tables / "integrity_flags.csv", index=False)
    (a.out / "headline_numbers.json").write_text(json.dumps(headline, indent=2, default=str))
    print(json.dumps(headline, indent=2, default=str))


if __name__ == "__main__":
    main()
