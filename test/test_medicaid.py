"""
Tests for the Medicaid parser (UnitedHealthcare, Elevance Health and CVS/Aetna).

Every test reads the real 2025 reports in ``test/data``.
"""
from pathlib import Path

import pytest

from authandeffect.parser import medicaid

DATA = Path(__file__).parent / "data"
UHC_PDF = DATA / "CMS-Interoperability-Medicaid-2025.pdf"
ELEVANCE_WA_PDF = DATA / "wa_medicaid_chip_priorauthsmetrics.pdf"
ELEVANCE_IN_PDF = DATA / "in_PAMetrics_HIP_EN.pdf"
AETNA_TX_PDF = DATA / "2025_ABHTX_CMS_Web_Metrics-Provider.pdf"
AETNA_VA_PDF = DATA / "2025_ABHVA_CMS_Web_Metrics-Member and Provider.pdf"
AETNA_OHIORISE_PDF = DATA / "OhioRise-FinalPDF.pdf"
AETNA_OH_MMP_PDF = DATA / "abhoh_PA_metric_reporting_template_MA_v3_Approved_H7172.pdf"
MEDICARE_PDFS = [
    DATA / "Hw3_only"/ "CMS-Interoperability-Medicare-Advantage-2025.pdf",
    DATA / "Hw3_only" / "H2593-medicare-prior-auths-metrics.pdf",
]


def by_type(path):
    """Parse one PDF and index its records by request_type."""
    return {r["request_type"]: r for r in medicaid.parse_pdf(path)}


# parsing all of test/data takes a few seconds, so only do it once
@pytest.fixture(name="df", scope="module")
def fixture_df():
    """The combined table built from every PDF in test/data."""
    return medicaid.to_dataframe(medicaid.parse_folder(DATA))


def test_smoke_parse_folder(df):
    """
    author: Claude Code
    reviewer:
    category: smoke test
    justification: parse_folder should run on test/data and give rows from all
        three insurers in one table
    """
    assert set(df["insurer"]) == {medicaid.UHC, medicaid.ELEVANCE, medicaid.AETNA}


def test_one_shot_uhc():
    """
    author: Claude Code
    reviewer:
    category: one-shot test
    justification: the UHC report has 45 plans (132 rows); the first row is
        Arizona Developmental Disabilities Program, Expedited, 615 cases
    """
    records = medicaid.parse_pdf(UHC_PDF)
    assert len(records) == 132
    assert len({r["plan_name"] for r in records}) == 45
    first = records[0]
    assert first["plan_name"] == "Arizona Developmental Disabilities Program"
    assert first["request_type"] == "expedited"
    assert first["total_requests"] == 615


def test_one_shot_elevance_wa():
    """
    author: Claude Code
    reviewer:
    category: one-shot test
    justification: values read off the Washington scorecard. pdfplumber puts
        item 11's value (4,385) on the line above "11.", so it must not get lost
    """
    rows = by_type(ELEVANCE_WA_PDF)
    assert rows["standard"]["approved_pct"] == 89.7
    assert rows["standard"]["total_requests"] == 67795
    assert rows["expedited"]["total_requests"] == 4385
    assert rows["total"]["extended_approved_pct"] == 0


def test_one_shot_aetna_tx():
    """
    author: Claude Code
    reviewer:
    category: one-shot test
    justification: values read off the Aetna Better Health of Texas report,
        including the appeal and extension rows that have their own "out of"
    """
    rows = by_type(AETNA_TX_PDF)
    assert rows["standard"]["approved"] == 38229
    assert rows["standard"]["appealed"] == 448
    assert rows["standard"]["extended_base"] == 4027
    assert rows["expedited"]["mean_days"] == 1.83
    assert rows["total"]["total_requests"] == 43387


def test_edge_uhc_wrong_cell_count():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: if pdfplumber splits or merges a column, a row has the wrong
        number of cells; split_uhc_row should raise instead of shifting values
    """
    with pytest.raises(ValueError):
        medicaid.split_uhc_row(["Kansas KanCare", "Standard"] + ["1"] * 10)


def test_edge_elevance_indiana_numbering():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: Indiana's scorecard adds count items and uses 5a/5b for
        "number extended" and "total requests" (Wisconsin uses them for
        percentages), so items must be read by wording, not by number
    """
    rows = by_type(ELEVANCE_IN_PDF)
    assert rows["standard"]["plan_name"] == "IN Medicaid (HIP)"
    assert rows["standard"]["approved"] == 390769
    assert rows["standard"]["appealed"] == 1567
    assert rows["total"]["extended_approved"] == 9
    assert rows["total"]["total_requests"] == 431833


def test_edge_aetna_ohiorise():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: OhioRISE has its own layout: "Appeals:" tables, labels after
        the numbers, a time table without units, and the plan name only in the
        file name
    """
    rows = by_type(AETNA_OHIORISE_PDF)
    assert rows["standard"]["plan_name"] == "Aetna Better Health of Ohio - OhioRISE"
    assert rows["standard"]["upheld"] == 150
    assert rows["expedited"]["approved_after_appeal"] == 3
    assert rows["standard"]["mean_days"] == 4


def test_edge_aetna_ohio_mmp():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: the Ohio Medicare-Medicaid plan only prints percentages and
        says "none" for extensions; counts must stay empty, not become 0
    """
    rows = by_type(AETNA_OH_MMP_PDF)
    assert rows["standard"]["lob"] == "Medicare-Medicaid (MMP)"
    assert rows["standard"]["approved_pct"] == 89.21
    assert rows["standard"]["approved"] is None
    assert rows["total"]["extended_approved_pct"] is None


def test_edge_aetna_virginia():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: pdfplumber splits 146,401 into "146,4 01", the extension
        table counts standard + expedited together (so it goes on the total
        row), and expedited times are in hours (28.92 hours = 1.205 days)
    """
    rows = by_type(AETNA_VA_PDF)
    assert rows["total"]["extended_base"] == 146401
    assert rows["standard"]["extended_approved"] is None
    assert rows["expedited"]["mean_days"] == pytest.approx(28.92 / 24)


def test_edge_medicare_reports_skipped():
    """
    author: Claude Code
    reviewer:
    category: edge test
    justification: we only want Medicaid; the Medicare Advantage reports look
        the same, so they must be skipped instead of added as "Medicaid"
    """
    assert not medicaid.parse_files(MEDICARE_PDFS)


def test_pattern_counts_add_up(df):
    """
    author: Claude Code
    reviewer:
    category: pattern test
    justification: wherever counts are reported, approved + denied = total
        requests. if a number lands in the wrong column, this breaks
    """
    rows = df[df["request_type"] != "total"].dropna(
        subset=["approved", "denied", "total_requests"])
    assert len(rows) > 0
    assert (rows["approved"] + rows["denied"] == rows["total_requests"]).all()


def test_pattern_percents_add_up(df):
    """
    author: Claude Code
    reviewer:
    category: pattern test
    justification: for every standard and expedited row, approved % + denied %
        should be 100 (allowing for rounding)
    """
    rows = df[df["request_type"] != "total"]
    total = rows["approved_pct"] + rows["denied_pct"]
    assert ((total - 100).abs() <= 0.15).all()


def test_pattern_one_table(df):
    """
    author: Claude Code
    reviewer:
    category: pattern test
    justification: all insurers must share the same columns, request types and
        lob values, so the table can be compared across companies
    """
    assert list(df.columns) == medicaid.COLUMNS
    assert set(df["request_type"]) <= set(medicaid.REQUEST_TYPES)
    assert set(df["lob"]) <= {"Medicaid", "CHIP", "Medicaid & CHIP",
                              "Medicare-Medicaid (MMP)", "Essential Plan (BHP)"}
