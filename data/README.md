# Data

The audit uses the CPUC's public **AV Program Quarterly Reporting** archives:
<https://www.cpuc.ca.gov/regulatory-services/licensing/transportation-licensing-and-analysis-branch/autonomous-vehicle-programs/quarterly-reporting>

`sources.csv` lists each archive used, with the SHA-256 checksum of the copy that was audited.

## Setup

1. Download each archive in `sources.csv` from the CPUC page (Deployment program: "Waymo"; Pilot program: "Download all reports").
2. Unzip each archive into its own folder under `data/raw/`, with the folder named after the archive, for example `data/raw/AV_Pilot_2026Q1/`.
3. Run `make all` from the repository root.

The raw archives aren't committed to this repository (about 15 GB unzipped). They're public records and can be downloaded from the CPUC at any time.

## Notes

- The CPUC may update posted files (for example, after ruling on confidentiality claims), so checksums can change over time.
- The 2025 Q4 and 2026 Q2 pilot archives in `sources.csv` were damaged in transfer and aren't used in this version.
