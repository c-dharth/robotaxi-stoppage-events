"""The C scanner must agree with an independent pandas implementation.

The unit tests run on small hand-made CSVs. The cross-check runs on every real
CPUC CSV under 20 MB when data/raw is present (skipped otherwise).
"""

from pathlib import Path

import pandas as pd
import pytest

from cpuc_audit.audit import FILLER, ensure_scanner, scan_csv
from cpuc_audit.catalog import is_excel_bytes

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def pandas_counts(path: Path):
    df = None
    for enc in ("utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    placeholder = len(df) > 0 and df.iloc[0, 0].strip().lower() == "data set redacted"
    if placeholder:
        df = df.iloc[1:]
    out = []
    for i in range(df.shape[1]):
        v = df.iloc[:, i].str.strip()
        non_empty = v.ne("") & ~v.str.lower().isin(FILLER)
        red = non_empty & v.str.upper().str.contains("REDACT", regex=False)
        out.append((int(non_empty.sum()), int(red.sum())))
    return placeholder, out


def write(tmp_path, text, name="t.csv"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_counts_quotes_and_filler(tmp_path):
    p = write(tmp_path, 'A,B,C\n1,"x, y",REDACTED\n,NA,"multi\nline"\n2,REDACTED,n/a\n')
    ph, cols, rows = scan_csv(str(p))
    assert not ph
    assert rows == 3
    assert [(n, r) for _, n, r in cols] == [(2, 0), (2, 1), (2, 1)]


def test_placeholder_row_excluded(tmp_path):
    p = write(tmp_path, "A,B\nData set redacted,\n,\n,\n")
    ph, cols, rows = scan_csv(str(p))
    assert ph and rows == 3
    assert [(n, r) for _, n, r in cols] == [(0, 0), (0, 0)]


def test_header_only_file_without_newline(tmp_path):
    p = write(tmp_path, "A,B,C")
    ph, cols, rows = scan_csv(str(p))
    assert not ph and rows == 0 and [c[0] for c in cols] == ["A", "B", "C"]


def test_crlf_and_bom(tmp_path):
    p = tmp_path / "w.csv"
    p.write_bytes("\ufeffA,B\r\n1,Redacted\r\n".encode("utf-8"))
    _, cols, rows = scan_csv(str(p))
    assert cols[0][0] == "A" and rows == 1 and cols[1][2] == 1


@pytest.mark.skipif(not RAW.exists(), reason="CPUC archives not downloaded")
def test_matches_pandas_on_real_files():
    ensure_scanner()
    files = [f for f in RAW.rglob("*.csv")
             if f.stat().st_size < 20e6 and not is_excel_bytes(f)]
    compared = 0
    for f in files:
        try:
            ph_p, cols_p = pandas_counts(f)
        except pd.errors.ParserError:
            continue   # not a table (e.g. a free-text cover sheet)
        ph_c, cols_c, _ = scan_csv(str(f))
        assert ph_c == ph_p, f
        assert len(cols_c) == len(cols_p), f
        assert [(n, r) for _, n, r in cols_c] == cols_p, f
        compared += 1
    assert compared > 150
    print(f"scanner matched pandas on {compared} files")
