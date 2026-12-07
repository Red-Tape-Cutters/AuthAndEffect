"""
HW3 tests for the UnitedHealthcare parser.
"""
import math
from pathlib import Path

import pytest

from authandeffect.parser.uhc import (
    ROW_KEYS,
    parse_number,
    parse_pdf,
    parse_row,
    to_dataframe,
)

PDF_PATH = (
    Path(__file__).parent.parent
    / "design"
    / "CMS-Interoperability-Medicare-Advantage-2025.pdf"
)
COUNT_KEYS = ["total_cases", "approved", "not_approved", "appeals_approved", "upheld"]


def test_smoke_parse_pdf():
    """
    author: Helenqinn
    reviewer: 
    category: smoke test
    justification: make sure parse_pdf runs 
    """
    parse_pdf(PDF_PATH)


def test_one_shot_pdf_shape():
    """
    author: Helenqinn
    reviewer: 
    category: one-shot test
    justification: the 2025 report has 63 contracts and 187 rows in total, starting with contract H0169 and ending with R7444.
    """
    df = to_dataframe(parse_pdf(PDF_PATH))
    assert len(df) == 187
    assert df["contract"].nunique() == 63
    assert df["contract"].iloc[0] == "H0169"
    assert df["contract"].iloc[-1] == "R7444"



def test_edge_parse_row_wrong_cell_count():
    """
    author: Helenqinn
    reviewer: 
    category: edge test
    justification: if pdfplumber splits or merges a column, a row arrives with the wrong number of cells
                parse_row should raise instead of quietly putting values under the wrong column names
    """
    with pytest.raises(ValueError):
        parse_row(["H0000", "Standard"] + ["1"] * 10)  # 12 cells: one missing
    with pytest.raises(ValueError):
        parse_row(["H0000", "Standard"] + ["1"] * 12)  # 14 cells: one extra



def test_pattern_counts_and_percents_agree():
    """
    author: Helenqinn
    reviewer: 
    category: pattern test
    justification: for every row in the report, approved + not approved must equal total cases, 
                and each % must match its count divided by total cases, allowing for rounding to one decimal place
    """
    for row in parse_pdf(PDF_PATH):
        name = f"{row['contract']} {row['type']}"
        total = row["total_cases"]
        assert row["approved"] + row["not_approved"] == total, name
        for key in ("approved", "not_approved", "upheld"):
            expected_pct = 100 * row[key] / total
            assert math.isclose(row[f"{key}_pct"], expected_pct, abs_tol=0.05), name

