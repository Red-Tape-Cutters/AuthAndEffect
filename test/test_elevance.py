"""
HW3 tests for the elevance parser
"""
from pathlib import Path

import pytest

from authandeffect.parser.elevance import (
    parse_pdf,
    parse_text,
)

PDF_PATH = (
    Path(__file__).parent
    / "data"
    / "H2593-medicare-prior-auths-metrics.pdf"
)

def test_smoke_elevance_parse_pdf():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: smoke test
    justification: make sure parse_pdf runs 
    """
    parse_pdf(PDF_PATH)

def test_one_shot_elevance_pdf_shape():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: one-shot test
    justification: the H2593 scorecard has a 96.9% standard approvals, 85.7% approved after appeal, and 98.5% expedited approvals.
    """
    record = parse_pdf(PDF_PATH)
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
        parse_text("this line does not start with a Scorecard:")

def test_pattern_elevance_approved_plus_denied():
    """
    author: xsu14159
    reviewer: none_ionizing_opinions, Helenqinn
    category: pattern test
    justification: for both standard and expedited requests, approved percentage + denied must equal 100%
    """
    record = parse_pdf(PDF_PATH)
    for kind in ("standard", "expedited"):
        approved = record[kind + "_approved_pct"]
        denied = record[kind + "_denied_pct"]
        assert approved is not None and denied is not None, kind
        assert round(approved + denied, 1) == 100, kind
