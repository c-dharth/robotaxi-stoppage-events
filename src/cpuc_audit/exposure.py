"""Monthly service volume from the public Month-Level tables.

Month-Level is the one template table that every operator publishes in full,
so it is the public baseline: how much service was provided while the
stoppage and incident detail was withheld.

CPUC mileage periods (TNC convention):
    Period 1: app on, vehicle waiting for a ride request
    Period 2: driving to pick up a passenger
    Period 3: passenger on board
"""

from __future__ import annotations

import re

import pandas as pd

NUMERIC = [
    "TotalTrips", "TotalVMTPeriod1", "TotalVMTPeriod2", "TotalVMTPeriod3",
    "TotalVMTZEV", "TotalPassengersCarried", "TotalPMT",
]


def _to_number(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip()
                         .replace({"": None}), errors="coerce")


def load_month_level(catalog: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, r in catalog[catalog["table"] == "Month-Level"].iterrows():
        if isinstance(r["sheet"], str):
            df = pd.read_excel(r["path"], sheet_name=r["sheet"], dtype=str, engine="openpyxl")
        else:
            df = pd.read_csv(r["path"], dtype=str, keep_default_na=False, encoding="utf-8-sig")
        df.columns = [re.sub(r"^\(\d+\)\s*", "", c).strip() for c in df.columns]
        df = df.dropna(how="all")
        if df.empty:
            continue
        out = pd.DataFrame({
            "program": r["program"], "quarter": r["quarter"],
            "operator": r["operator"], "service": r["service"],
            "year": _to_number(df["Year"]).astype("Int64"),
            "month": _to_number(df["Month"]).astype("Int64"),
        })
        for c in NUMERIC:
            out[c] = _to_number(df[c]) if c in df else pd.NA
        rows.append(out.dropna(subset=["year", "month"]))
    m = pd.concat(rows, ignore_index=True)
    m["vmt_total"] = m[["TotalVMTPeriod1", "TotalVMTPeriod2", "TotalVMTPeriod3"]].sum(axis=1, min_count=1)
    m["date"] = pd.to_datetime(dict(year=m["year"], month=m["month"], day=1))
    return m.sort_values(["program", "operator", "service", "date"]).reset_index(drop=True)


def quarterly_volume(month: pd.DataFrame) -> pd.DataFrame:
    keys = ["program", "quarter", "operator", "service"]
    q = month.groupby(keys, as_index=False).agg(
        trips=("TotalTrips", "sum"),
        vmt_total=("vmt_total", "sum"),
        vmt_passenger=("TotalVMTPeriod3", "sum"),
        passengers=("TotalPassengersCarried", "sum"),
        months=("month", "nunique"),
    )
    return q
