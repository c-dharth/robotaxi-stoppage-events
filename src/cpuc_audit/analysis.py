"""Turn the table audit into report-level findings and headline numbers.

A "report" is one operator's filing for one program, service and quarter
(for example: Waymo, Deployment, Driverless, 2026Q1).
"""

from __future__ import annotations

import pandas as pd

from .catalog import TEMPLATE_TABLES

QUARTER_ORDER = ["2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"]
PILOT_THRESHOLD = 300   # trips per quarter (CPUC D.24-11-002)
REPORT_KEYS = ["program", "quarter", "operator", "service"]
USABLE = {"Public"}     # a table counts as usable only if published as intended


def report_table(audit: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """One row per new-template report: volume, requirement, stoppage disclosure."""
    reports = audit[REPORT_KEYS].drop_duplicates()
    reports = reports.merge(volume, on=REPORT_KEYS, how="left")
    reports["trips"] = reports["trips"].fillna(0)
    reports["vmt_total"] = reports["vmt_total"].fillna(0)
    reports["stoppage_reporting_required"] = (
        (reports["program"] == "Deployment") | (reports["trips"] > PILOT_THRESHOLD)
    )
    status = audit.pivot_table(index=REPORT_KEYS, columns="table",
                               values="table_status", aggfunc="first")
    for t in TEMPLATE_TABLES:
        if t not in status:
            status[t] = pd.NA
    status = status[TEMPLATE_TABLES].fillna("Not filed")
    status.columns = [f"status_{c}" for c in status.columns]
    reports = reports.merge(status.reset_index(), on=REPORT_KEYS, how="left")
    reports["tables_not_filed"] = sum(
        (reports[f"status_{t}"] == "Not filed").astype(int) for t in TEMPLATE_TABLES
    )
    reports["quarter"] = pd.Categorical(reports["quarter"], QUARTER_ORDER, ordered=True)
    return reports.sort_values(["program", "operator", "service", "quarter"]).reset_index(drop=True)


def field_disclosure(audit: pd.DataFrame, fields: pd.DataFrame) -> pd.DataFrame:
    """Share of substantive fields the public can see, by operator and table.

    Only tables that contain records are counted, so an empty table filed
    with zero events does not inflate the public share.
    """
    with_records = audit[audit["table_status"] != "No records"][REPORT_KEYS + ["table"]]
    f = fields.merge(with_records, on=REPORT_KEYS + ["table"], how="inner")
    f = f[f["field_status"] != "empty"]
    g = (f.groupby(["operator", "service", "table"])["field_status"]
          .value_counts().unstack(fill_value=0))
    for c in ["public", "partial", "redacted", "withheld"]:
        if c not in g:
            g[c] = 0
    g["fields"] = g[["public", "partial", "redacted", "withheld"]].sum(axis=1)
    g["share_public"] = g["public"] / g["fields"]
    g["share_hidden"] = (g["redacted"] + g["withheld"]) / g["fields"]
    g["share_partial"] = g["partial"] / g["fields"]
    return g.reset_index()


FAILURE_SHARE = 0.05   # partly shown fields above this share of values count as a failure


def redaction_regressions(audit: pd.DataFrame, fields: pd.DataFrame) -> pd.DataFrame:
    """Fields shown in part in a quarter after being fully hidden in an earlier one.

    A field that the same operator fully redacted before, and that is now only
    partly redacted, signals a redaction problem. If more than FAILURE_SHARE of
    its values are shown, the redaction step largely failed; below that, a few
    stray rows are out of line with the rest (typically misaligned rows).
    """
    f = fields.copy()
    f["qi"] = f["quarter"].map({q: i for i, q in enumerate(QUARTER_ORDER)})
    keys = ["program", "operator", "service", "table", "field"]
    out = []
    for _, grp in f.sort_values("qi").groupby(keys):
        hidden_before = False
        for _, r in grp.iterrows():
            if r["field_status"] == "partial" and hidden_before:
                out.append(r[keys + ["quarter", "share_shown"]].to_dict())
            if r["field_status"] in {"redacted", "withheld"}:
                hidden_before = True
    if not out:
        return pd.DataFrame(columns=["program", "quarter", "operator", "service", "table",
                                     "kind", "fields_affected"])
    reg = pd.DataFrame(out)
    reg["kind"] = (reg["share_shown"] > FAILURE_SHARE).map(
        {True: "failure", False: "stray rows"})
    return (reg.groupby(["program", "quarter", "operator", "service", "table", "kind"])
               .agg(fields_affected=("field", "count")).reset_index())


def integrity_flags(audit: pd.DataFrame, regressions: pd.DataFrame) -> pd.DataFrame:
    """Every table whose public version deviates from a clean redaction."""
    rows = []
    for _, r in audit.iterrows():
        base = {k: r[k] for k in REPORT_KEYS + ["table"]}
        if r["table_status"] == "Whole table withheld":
            rows.append({**base, "issue": "Whole table replaced instead of cell-level redaction"})
        if r["withheld_table_keeps_row_lines"]:
            rows.append({**base, "issue": "Withheld table keeps one line per record (record count visible)"})
        if r["residual_values_in_withheld_table"]:
            rows.append({**base, "issue": "Withheld table still contains values"})
        if r["header_names_redacted"] > 0:
            rows.append({**base, "issue": f"{r['header_names_redacted']} column headers replaced with 'Redacted'"})
        if r["disguised_excel_file"]:
            rows.append({**base, "issue": "Excel workbook published with a .csv extension"})
    for _, r in regressions.iterrows():
        if r["kind"] == "failure":
            issue = (f"{r['fields_affected']} fields shown in a substantial share of rows after "
                     "being fully redacted in earlier quarters (redaction failure)")
        else:
            issue = (f"{r['fields_affected']} fields shown in a few stray rows after being fully "
                     "redacted in earlier quarters (likely misaligned rows)")
        rows.append({k: r[k] for k in REPORT_KEYS + ["table"]} | {"issue": issue})
    return pd.DataFrame(rows)


def headline_numbers(reports: pd.DataFrame, disclosure: pd.DataFrame,
                     audit: pd.DataFrame, flags: pd.DataFrame, month: pd.DataFrame) -> dict:
    """Every number quoted in the README, report and paper comes from here."""
    req = reports[reports["stoppage_reporting_required"]]
    si = req["status_Stoppage-Incident"]
    sf = req["status_Stoppage-Fleet"]
    with_service = req[req["trips"] > 0]
    usable_si = with_service["status_Stoppage-Incident"].isin(USABLE)
    usable_sf = with_service["status_Stoppage-Fleet"].isin(USABLE)

    waymo_dep = month[(month["program"] == "Deployment") & (month["operator"] == "Waymo")
                      & (month["service"] == "Driverless")].sort_values("date")
    first, last = waymo_dep.iloc[0], waymo_dep.iloc[-1]

    def share(op, table, service="Driverless"):
        row = disclosure[(disclosure["operator"] == op) & (disclosure["table"] == table)
                         & (disclosure["service"] == service)]
        return float(row["share_public"].iloc[0]) if len(row) else None

    template = audit[audit["table"].isin(TEMPLATE_TABLES)]
    return {
        "quarters_covered": f"{QUARTER_ORDER[0]} to {QUARTER_ORDER[-1]}",
        "n_template_tables_audited": int(len(template)),
        "n_reports_new_template": int(len(reports)),
        "n_reports_stoppage_required": int(len(req)),
        "n_required_reports_with_service": int(len(with_service)),
        "stoppage_incident_status_required": si.value_counts().to_dict(),
        "stoppage_fleet_status_required": sf.value_counts().to_dict(),
        "required_reports_with_usable_stoppage_incident": int(usable_si.sum()),
        "required_reports_with_usable_stoppage_fleet": int(usable_sf.sum()),
        "trips_in_required_reports": float(with_service["trips"].sum()),
        "vmt_in_required_reports": float(with_service["vmt_total"].sum()),
        "trips_with_usable_stoppage_data": float(with_service.loc[usable_si, "trips"].sum()),
        "waymo_deployment_first_month": first["date"].strftime("%Y-%m"),
        "waymo_deployment_first_month_trips": float(first["TotalTrips"]),
        "waymo_deployment_first_month_vmt": float(first["vmt_total"]),
        "waymo_deployment_last_month": last["date"].strftime("%Y-%m"),
        "waymo_deployment_last_month_trips": float(last["TotalTrips"]),
        "waymo_deployment_last_month_vmt": float(last["vmt_total"]),
        "waymo_deployment_total_trips": float(waymo_dep["TotalTrips"].sum()),
        "waymo_deployment_total_vmt": float(waymo_dep["vmt_total"].sum()),
        "share_public_fields_driverless": {
            f"{op} {t}": share(op, t)
            for op in ["Waymo", "Zoox"] for t in TEMPLATE_TABLES if share(op, t) is not None
        },
        "n_tables_whole_withheld": int((template["table_status"] == "Whole table withheld").sum()),
        "n_tables_fully_redacted": int((template["table_status"] == "Fully redacted").sum()),
        "n_tables_public": int((template["table_status"] == "Public").sum()),
        "n_tables_partially_redacted": int((template["table_status"] == "Partially redacted").sum()),
        "n_tables_no_records": int((template["table_status"] == "No records").sum()),
        "n_integrity_issues": int(len(flags)),
        "integrity_issue_types": flags["issue"].str.replace(r"^\d+ ", "N ", regex=True)
                                              .value_counts().to_dict() if len(flags) else {},
    }
