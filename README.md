# Mandated but Unseen

**An audit of public disclosure in California's robotaxi stoppage-event reporting, 2025–2026**

Since 2025, California's Public Utilities Commission (CPUC) has required robotaxi operators to report **stoppage events**: times a driverless car stops and can't continue without outside help, often blocking traffic, transit or emergency responders. The reports are posted online, but operators can ask for parts to be kept confidential, and those parts are redacted while the CPUC reviews the claims.

This project measures **how much of the required data the public can actually see**. It audits every field of every table in the CPUC quarterly reports from 2025 Q1 to 2026 Q3.

📄 **Paper:** [`paper/main.pdf`](paper/main.pdf)

## Key findings

| | |
|---|---|
| Reports required to include stoppage data (with real service) | **18** |
| ...that published **usable** stoppage data | **0** |
| Passenger trips covered by those reports | **22.8 million** |
| Vehicle miles covered | **156.5 million** |
| Confidentiality declarations that claim the stoppage tables | **15 of 15** |
| Table types published in full by every operator | **1** (monthly totals) |
| Redaction-integrity issues found | **31** |

- **Waymo** replaced its stoppage table with a one-line "Data set redacted" placeholder in all 11 driverless reports, instead of redacting cell by cell as the CPUC's posting guidance describes. In 10 of them, the file still has one blank line per record, so the event count Waymo claimed as confidential is visible.
- **Zoox** redacted every stoppage field, except in its 2026 Q3 filing. There, a failed redaction exposed a substantial share of rows in three tables, including rider trip data Zoox's own declaration calls privacy-sensitive. **This project does not use or publish any of that data, and the CPUC was notified before publication.**
- Public service grew fast while the stoppage data stayed unusable to the public: Waymo's driverless deployment went from 550,457 trips in January 2025 to 1,528,823 in September 2026.

![Stoppage table status by report and quarter](outputs/figures/fig2_stoppage_disclosure_grid.png)

![Share of fields the public can see](outputs/figures/fig1_field_disclosure.png)

## How the audit works

1. **Catalog** (`catalog.py`): maps every file and spreadsheet sheet in the CPUC archives to an operator, program, service, quarter and template table. It also detects files whose format doesn't match their extension.
2. **Field audit** (`audit.py` + `csvscan.c`): classifies every field as *public*, *partial*, *redacted*, *withheld* or *empty*. A small C scanner handles the large CSVs (some over 300 MB) in a single pass. It's tested against pandas on 186 real files.
3. **Claims** (`claims.py`): reads each confidentiality declaration to see which tables it claims.
4. **Findings** (`analysis.py`): figures out which reports must include stoppage data, which tables are usable, and where redaction went wrong.
5. **Exposure** (`exposure.py`): monthly trips and miles from the one table every operator publishes in full.

Every number in the paper is generated from `outputs/headline_numbers.json` by `paper/make_numbers.py`, so the text can't drift from the data.

### Data handling

The audit records **only whether a field is visible, never its contents**. It never reports record counts for tables whose row count an operator claimed as confidential. Data exposed by failed redactions isn't analyzed. The outputs in this repo contain no claimed data.

## Reproduce it

```bash
pip install -r requirements.txt          # pandas, openpyxl, matplotlib, pytest; needs gcc and pdftotext
# Download the CPUC archives listed in data/sources.csv into data/raw/ and unzip each into its own folder
make all        # audit -> figures -> paper numbers -> paper PDF
make test       # 27 tests, including the scanner cross-check on the real files
```

The full audit takes about 4 minutes on a laptop. Source archives, checksums and download instructions are in [`data/`](data/README.md).

## Repository layout

```
src/cpuc_audit/     audit pipeline (Python + one C file)
outputs/tables/     field-, table- and report-level results (CSV)
outputs/figures/    figures (PNG and PDF)
paper/              LaTeX source, generated numbers, compiled PDF
tests/              unit tests and the scanner cross-check
data/               source manifest with SHA-256 checksums
```

## Limitations

- Two pilot archives (2025 Q4 and 2026 Q2) were damaged in transfer and are not included yet.
- The audit reflects the files as posted when downloaded, and the CPUC may revise them.
- It measures what is visible, not whether the confidentiality claims are justified.

## Author

**Siddhartha Vaddempudi**. Independent research, December 2026.

Code: MIT License. Source data: public records from the California Public Utilities Commission.
