"""Unit tests for catalog naming rules and audit classification."""

import pandas as pd
import pytest

from cpuc_audit.analysis import redaction_regressions
from cpuc_audit.audit import audit_table, normalize_header
from cpuc_audit.catalog import classify_service, classify_table, parse_archive


@pytest.mark.parametrize("name,expected", [
    ("df328511-AV_Pilot_-_2025_Q1", ("Pilot", "2025Q1")),
    ("Waymo_Deployment_2026Q2_3", ("Deployment", "2026Q2")),
    ("9501034c-Waymo_Driverless_Deployment_2025_Q1", ("Deployment", "2025Q1")),
])
def test_parse_archive(name, expected):
    assert parse_archive(name) == expected


@pytest.mark.parametrize("name,expected", [
    ("PSG0038152_2026_11_AV_Stoppage-Incident_Part0-Deployment-Public", "Stoppage-Incident"),
    ("PSG0038152_2025_11_AV_Stoppage_Incidents_Part0-Pilot-Public", "Stoppage-Incident"),
    ("PSG0038152_2025_05_AV_Stoppage Fleet_Part0-Public", "Stoppage-Fleet"),
    ("PSG0038152_2026_05_AV_Month_Part0-Deployment", "Month-Level"),
    ("PSG0038152_2026_05_AV_Monthly_Tract_Part0-Deployment-Public", "Monthly Tract"),
    ("PSG0038152_2025_08_AV_Trips_Part2-Deployment-Public", "Trips"),
    ("Trip-Level", "Trips"),
    ("PSG0038152_2025_08_AV_ Charging_Sessions-Deployment-Public", "Charging-Sessions"),
    ("PSG0038152_2025_08_AV_ Chargers-Deployment-Public", "Chargers"),
    ("PSG0038152_2025_11_AV_Reference_Key-Deployment", "Notes"),
    ("Q3 2026 (July-Sept)", "Legacy"),
    ("DriverlessPilotProgramReport", "Legacy"),
])
def test_classify_table(name, expected):
    assert classify_table(name) == expected


def test_classify_service():
    assert classify_service("Waymo/Driverless Pilot (Public)/x.csv") == "Driverless"
    assert classify_service("Zoox/Drivered/x.csv") == "Drivered"
    assert classify_service("Tensor/x.xlsx") == "Unspecified"


def test_normalize_header():
    assert normalize_header("(3) ManualCount") == "ManualCount"
    assert normalize_header("NHTSAReportID4.1") == "NHTSAReportID4"


def _rows(path):
    return pd.DataFrame([{"path": str(path), "sheet": None, "disguised_excel": False}])


def test_status_public_partial_redacted(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("TCPID,A,B,C\nX,1,REDACTED,REDACTED\nX,2,3,REDACTED\n")
    summary, fields = audit_table(_rows(p))
    status = {f["field"]: f["field_status"] for f in fields}
    assert status == {"A": "public", "B": "partial", "C": "redacted"}
    assert summary["table_status"] == "Partially redacted"
    assert [f["share_shown"] for f in fields if f["field"] == "B"] == [0.5]


def test_status_withheld_with_row_lines_and_residual(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("TCPID,A,B\nData set redacted,,\n,,\n,,2026-10-01\n")
    summary, _ = audit_table(_rows(p))
    assert summary["table_status"] == "Whole table withheld"
    assert summary["withheld_table_keeps_row_lines"]
    assert summary["residual_values_in_withheld_table"]


def test_status_withheld_single_line(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("TCPID,A\nData set redacted,\n")
    summary, _ = audit_table(_rows(p))
    assert summary["table_status"] == "Whole table withheld"
    assert not summary["withheld_table_keeps_row_lines"]


def test_status_no_records_and_redacted_headers(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("TCPID,Year,A,B")
    assert audit_table(_rows(p))[0]["table_status"] == "No records"
    q = tmp_path / "u.csv"
    q.write_text("TCPID,Redacted,Redacted,C\nX,Redacted,Redacted,1\n")
    summary, fields = audit_table(_rows(q))
    assert summary["header_names_redacted"] == 2
    assert [f["field"] for f in fields] == ["Redacted", "Redacted #2", "C"]


def test_regression_failure_vs_stray_rows():
    base = dict(program="Pilot", operator="Z", service="Driverless", table="Trips")
    fields = pd.DataFrame([
        {**base, "quarter": "2025Q3", "field": "F", "field_status": "redacted", "share_shown": None},
        {**base, "quarter": "2026Q1", "field": "F", "field_status": "partial", "share_shown": 0.70},
        {**base, "quarter": "2025Q3", "field": "G", "field_status": "redacted", "share_shown": None},
        {**base, "quarter": "2026Q1", "field": "G", "field_status": "partial", "share_shown": 0.001},
        {**base, "quarter": "2025Q3", "field": "H", "field_status": "public", "share_shown": None},
        {**base, "quarter": "2026Q1", "field": "H", "field_status": "partial", "share_shown": 0.5},
    ])
    reg = redaction_regressions(pd.DataFrame(), fields)
    kinds = dict(zip(reg["kind"], reg["fields_affected"]))
    assert kinds == {"failure": 1, "stray rows": 1}
