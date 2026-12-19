"""Static figures for the paper and README (PNG + PDF)."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import pandas as pd

from .analysis import QUARTER_ORDER
from .catalog import TEMPLATE_TABLES

INK = "#191919"
INK2 = "#666666"
GRID = "#e6e6e6"
STATUS_COLORS = {          # ordinal: visible -> hidden
    "public": "#1b64be",
    "partial": "#84b9f3",
    "redacted": "#b3b3b3",
    "withheld": "#5c5c5c",
}
CELL_COLORS = {
    "Public": "#1b64be",
    "Partially redacted": "#84b9f3",
    "Fully redacted": "#b3b3b3",
    "Whole table withheld": "#5c5c5c",
    "No records": "#f2f2f2",
    "Not filed": "#ffffff",
    "Not obtained": "#ffffff",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID,
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150,
})


def _save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.png", bbox_inches="tight", dpi=200)
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_field_disclosure(disclosure: pd.DataFrame, out: Path) -> None:
    """Share of fields public / partial / redacted / withheld, per table (driverless)."""
    d = disclosure[disclosure["service"] == "Driverless"]
    ops = ["Waymo", "Zoox"]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.6), sharey=True)
    order = list(reversed(TEMPLATE_TABLES))
    for ax, op in zip(axes, ops):
        sub = d[d["operator"] == op].set_index("table").reindex(order)
        left = pd.Series(0.0, index=order)
        for status, color in STATUS_COLORS.items():
            share = (sub[status] / sub["fields"]).fillna(0)
            ax.barh(order, share, left=left, color=color, height=0.62,
                    edgecolor="white", linewidth=1.5)
            left += share
        for i, t in enumerate(order):
            pub = sub.loc[t, "share_public"] if t in sub.index else float("nan")
            if pd.notna(pub):
                ax.text(1.02, i, f"{pub:.0%}", va="center", ha="left", color=INK, fontsize=8)
        ax.set_xlim(0, 1.13)
        ax.set_xticks([0, 0.5, 1])
        ax.set_xticklabels(["0%", "50%", "100%"])
        ax.set_title(f"{op} (driverless)", loc="left", color=INK, fontsize=10, fontweight="bold")
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.tick_params(axis="y", length=0)
    axes[0].set_xlabel("Share of fields")
    axes[1].set_xlabel("Share of fields")
    fig.text(0.985, 0.93, "% public", ha="right", color=INK2, fontsize=8)
    handles = [Patch(color=c, label=s.capitalize()) for s, c in STATUS_COLORS.items()]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False,
               bbox_to_anchor=(0.55, -0.06))
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _save(fig, out, "fig1_field_disclosure")


def fig_stoppage_grid(reports: pd.DataFrame, out: Path) -> None:
    """Status of the Stoppage-Incident and Stoppage-Fleet tables, report by quarter."""
    r = reports[reports["stoppage_reporting_required"] & (reports["trips"] > 0)].copy()
    r["label"] = r["operator"] + " · " + r["service"] + " · " + r["program"]
    labels = sorted(r["label"].unique(), key=lambda s: (s.split(" · ")[0], s))
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 3.9), sharex=True)
    for ax, table in zip(axes, ["Stoppage-Incident", "Stoppage-Fleet"]):
        for yi, lab in enumerate(labels):
            for xi, q in enumerate(QUARTER_ORDER):
                row = r[(r["label"] == lab) & (r["quarter"].astype(str) == q)]
                status = row[f"status_{table}"].iloc[0] if len(row) else "Not obtained"
                color = CELL_COLORS[status]
                ax.add_patch(plt.Rectangle((xi, yi), 0.94, 0.86, facecolor=color,
                                           edgecolor=GRID if status in {"Not obtained", "Not filed", "No records"} else color))
                short = {"Whole table withheld": "Withheld", "Fully redacted": "Redacted",
                         "Partially redacted": "Partial*", "No records": "None",
                         "Not filed": "Not filed", "Not obtained": "–", "Public": "Public"}[status]
                dark = status in {"Whole table withheld", "Public"}
                ax.text(xi + 0.47, yi + 0.43, short, ha="center", va="center", fontsize=6.6,
                        color="white" if dark else INK)
        ax.set_xlim(0, len(QUARTER_ORDER))
        ax.set_ylim(len(labels), 0)
        ax.set_yticks([i + 0.43 for i in range(len(labels))])
        ax.set_yticklabels(labels, fontsize=7.5)
        ax.set_title(table, loc="left", color=INK, fontsize=10, fontweight="bold")
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    axes[1].set_xticks([i + 0.47 for i in range(len(QUARTER_ORDER))])
    axes[1].set_xticklabels(QUARTER_ORDER)
    fig.text(0.01, -0.02, "* Claimed confidential in full by the operator; shown because "
             "redaction failed. Not analyzed.   – Archive not obtained or not filed under "
             "the new template.", fontsize=6.6, color=INK2)
    fig.tight_layout()
    _save(fig, out, "fig2_stoppage_disclosure_grid")


def fig_volume(month: pd.DataFrame, out: Path) -> None:
    """Public monthly service volume: the exposure whose stoppage detail is withheld."""
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8))
    specs = [
        (("Deployment", "Waymo", "Driverless"), 1e6, "Waymo driverless deployment", "trips per month (millions)"),
        (("Pilot", "Zoox", "Driverless"), 1e3, "Zoox driverless pilot", "trips per month (thousands)"),
    ]
    for ax, ((prog, op, svc), scale, title, ylabel) in zip(axes, specs):
        s = month[(month["program"] == prog) & (month["operator"] == op)
                  & (month["service"] == svc)].sort_values("date")
        full = pd.DataFrame({"date": pd.date_range("2025-01-01", "2026-09-01", freq="MS")})
        s = full.merge(s, on="date", how="left")
        ax.plot(s["date"], s["TotalTrips"] / scale, color="#1b64be", linewidth=2,
                marker="o", markersize=3.2)
        ax.set_title(title, loc="left", color=INK, fontsize=10, fontweight="bold")
        ax.set_ylabel(ylabel)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b\n%Y"))
        ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=[1, 7]))
    axes[1].text(0.02, 0.96, "Gaps: quarters whose archives\ncould not be read", transform=axes[1].transAxes,
                 va="top", fontsize=6.8, color=INK2)
    fig.tight_layout()
    _save(fig, out, "fig3_public_service_volume")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("outputs"))
    a = p.parse_args()
    t = a.out / "tables"
    figs = a.out / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    disclosure = pd.read_csv(t / "field_disclosure_by_table.csv")
    reports = pd.read_csv(t / "report_summary.csv")
    month = pd.read_csv(t / "monthly_volume.csv")
    month["date"] = pd.to_datetime(dict(year=month["year"], month=month["month"], day=1))
    fig_field_disclosure(disclosure, figs)
    fig_stoppage_grid(reports, figs)
    fig_volume(month, figs)
    print("figures written to", figs)


if __name__ == "__main__":
    main()
