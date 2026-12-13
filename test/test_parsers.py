"""
HW3 tests for the UnitedHealthcare and Elevance Health parsers.
"""
import math
from pathlib import Path

import numpy as np
import pytest

from authandeffect.parser import elevance, uhc

UHC_PDF = (
    Path(__file__).parent
    / "data"
    / "CMS-Interoperability-Medicare-Advantage-2025.pdf"
)
COUNT_KEYS = ["total_cases", "approved", "not_approved", "appeals_approved", "upheld"]

ELEVANCE_PDF = (
    Path(__file__).parent
    / "data"
    / "H2593-medicare-prior-auths-metrics.pdf"
)


def test_smoke_uhc_parse_pdf():
    """
    author: Helenqinn
    reviewer: xsu14159
    category: smoke test
    justification: make sure parse_pdf runs 
    """
    uhc.parse_pdf(UHC_PDF)


def test_one_shot_uhc_pdf_shape():
    """
    author: Helenqinn
    reviewer: xsu14159
    category: one-shot test
    justification: the 2025 report has 63 contracts and 187 rows in total, starting with contract H0169 and ending with R7444.
    """
    df = uhc.to_dataframe(uhc.parse_pdf(UHC_PDF))
    assert len(df) == 187
    assert df["contract"].nunique() == 63
    assert df["contract"].iloc[0] == "H0169"
    assert df["contract"].iloc[-1] == "R7444"



def test_edge_uhc_parse_row_wrong_cell_count():
    """
    author: Helenqinn
    reviewer: xsu14159
    category: edge test
    justification: if pdfplumber splits or merges a column, a row arrives with the wrong number of cells
                parse_row should raise instead of quietly putting values under the wrong column names
    """
    with pytest.raises(ValueError):
        uhc.parse_row(["H0000", "Standard"] + ["1"] * 10)  # 12 cells: one missing
    with pytest.raises(ValueError):
        uhc.parse_row(["H0000", "Standard"] + ["1"] * 12)  # 14 cells: one extra



def test_pattern_uhc_counts_and_percents_agree():
    """
    author: Helenqinn
    reviewer: xsu14159
    category: pattern test
    justification: for every row in the report, approved + not approved must equal total cases, 
                and each % must match its count divided by total cases, allowing for rounding to one decimal place
    """
    for row in uhc.parse_pdf(UHC_PDF):
        name = f"{row['contract']} {row['type']}"
        total = row["total_cases"]
        assert row["approved"] + row["not_approved"] == total, name
        for key in ("approved", "not_approved", "upheld"):
            expected_pct = 100 * row[key] / total
            assert math.isclose(row[f"{key}_pct"], expected_pct, abs_tol=0.05), name


def test_smoke_elevance_parse_pdf():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: smoke test
    justification: make sure parse_pdf runs 
    """
    elevance.parse_pdf(ELEVANCE_PDF)


def test_one_shot_elevance_pdf_shape():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: one-shot test
    justification: the H2593 scorecard has a 96.9% standard approvals, 85.7% approved after appeal, and 98.5% expedited approvals，
                which should be correctly parsed into the corresponding fields in the record.
    """
    record = elevance.parse_pdf(ELEVANCE_PDF)
    assert record["contract"] == "H2593"
    assert record["standard_approved_pct"] == 96.9
    assert record["standard_approved_after_appeal_pct"] == 85.7
    assert record["expedited_approved_pct"] == 98.5


def test_edge_elevance_not_a_scorecard():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: edge test
    justification: if the text does not contain a scorecard header, it should raise instead of returning an empty record
    """
    with pytest.raises(ValueError):
        elevance.parse_text("this line does not start with a Scorecard:")


def test_pattern_elevance_approved_plus_denied():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: pattern test
    justification: for both standard and expedited requests, approved percentage + denied must equal 100%
    """
    record = elevance.parse_pdf(ELEVANCE_PDF)
    for kind in ("standard", "expedited"):
        approved = record[kind + "_approved_pct"]
        denied = record[kind + "_denied_pct"]
        assert approved is not None and denied is not None, kind
        assert round(approved + denied, 1) == 100, kind

def test_smoke_uhc_parse_number():
    """
    author: koufigar
    reviewer: xsu14159, Helenqinn
    category: smoke test on the UnitedHealthcare parser
    justification: to make sure the parse_number function in the uhc parser runs.
    (just picked one of the strings from the pdf)
    """
    uhc.parse_number("52.6%")

def test_uhc_parse_number(): 
    """
    author: koufigar
    reviewer: xsu14159, Helenqinn
    category: one shot test on the UnitedHealthcare parser
    justification: I am giving it specific string, like 52.6%, and I expect it to get rid of the % sign and give me the float 52.6.
    """
    np.testing.assert_allclose(uhc.parse_number("52.6%"), 52.6)

def test_edge_uhc_parse_number():
    """
    author: koufigar
    reviewer: xsu14159, Helenqinn
    category: edge test on the UnitedHealthcare parser
    justification: to make sure that if I give it a "bad input", it will throw an error!
      In the parse_number function that Ruihan wrote, if a cell is not in MISSING = {"", "N/A", "NaN"} and can't be converted to a float, it throws a
      ValueError. "NA" is not in the MISSING set and the function doesnt recognize it as a missing value so it doesnt return None! This matters
      because if a real report uses in a cell, parse_pdf would crash on the whole file instead of skipping one missing value
    """
    with pytest.raises(ValueError):
        uhc.parse_number("NA")

def test_pattern_uhc_parse_number():
    """
    author: koufigar
    reviewer: xsu14159, Helenqinn
    category: pattern test on the UnitedHealthcare parser
    justification: I am decorating the number with a %, and expect to get the same number! Mixing it with negative and large values!
    (Note: I struggled with coming up with this... I did so many iterations and asked Claude if this could be a pattern test but I asked to not just tell me! I write the idea but needed help with syntax at the end too!)
    """
    def check(number):
        cell = f"{number}%"
        assert np.isclose(uhc.parse_number(cell), number)

    for number in [-24, 2004]:
        check(number)