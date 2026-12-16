"""
Tests for authandeffect.visualization.state_map.
"""
from pathlib import Path

import pandas as pd
import pytest

from authandeffect.visualization import state_map

RESULTS_CSV = Path(__file__).parent.parent / "results" / "medicaid_pa_2025.csv"

COLUMNS = ["insurer", "state", "plan_name", "lob", "request_type",
           "total_requests", "denied_pct", "median_days"]
ROWS = [
    # Texas: two plans, very different sizes
    ("UnitedHealthcare", "TX", "Texas STAR", "Medicaid", "standard", 900, 10.0, 2.0),
    ("Elevance Health", "TX", "TX Medicaid", "Medicaid", "standard", 100, 30.0, 4.0),
    # Ohio: one plan with no request count, as Elevance often reports
    ("Elevance Health", "OH", "OH CHIP", "CHIP", "standard", None, 5.0, 1.0),
    # rows that must be ignored for standard requests
    ("UnitedHealthcare", "TX", "Texas STAR", "Medicaid", "expedited", 50, 90.0, 0.5),
    ("UnitedHealthcare", "TX", "Texas STAR", "Medicaid", "total", 950, None, None),
]


@pytest.fixture
def df():
    return pd.DataFrame(ROWS, columns=COLUMNS)


def by_state(summary):
    return summary.set_index("state")


def test_summary_one_row_per_state(df):
    summary = state_map.state_summary(df)
    assert list(summary.columns) == state_map.SUMMARY_COLUMNS
    assert list(summary["state"]) == ["OH", "TX"]
    assert by_state(summary).loc["TX", "state_name"] == "Texas"


def test_summary_plain_average(df):
    tx = by_state(state_map.state_summary(df)).loc["TX"]
    assert tx["value"] == pytest.approx(20.0)  # (10 + 30) / 2
    assert tx["n_plans"] == 2
    assert (tx["min"], tx["max"]) == (10.0, 30.0)
    assert tx["insurers"] == "Elevance Health, UnitedHealthcare"


def test_summary_weighted_by_requests(df):
    summary = by_state(state_map.state_summary(df, weighted=True))
    assert summary.loc["TX", "value"] == pytest.approx(12.0)  # (900*10 + 100*30) / 1000
    assert "OH" not in summary.index  # no request count, so left out


def test_summary_request_type_and_filters(df):
    expedited = by_state(state_map.state_summary(df, request_type="expedited"))
    assert expedited.loc["TX", "value"] == 90.0

    uhc_only = by_state(state_map.state_summary(df, insurers="UnitedHealthcare"))
    assert list(uhc_only.index) == ["TX"]
    assert uhc_only.loc["TX", "value"] == 10.0

    chip = state_map.state_summary(df, lobs=["CHIP"])
    assert list(chip["state"]) == ["OH"]


def test_summary_total_rows_without_rates_give_empty_table(df):
    assert state_map.state_summary(df, request_type="total").empty


def test_plot_state_map(df):
    pytest.importorskip("plotly")
    fig = state_map.plot_state_map(df, metric="median_days")
    trace = fig.data[0]
    assert list(trace.locations) == ["OH", "TX"]
    assert list(trace.z) == [1.0, 3.0]
    assert fig.layout.geo.scope == "usa"


def test_plot_state_map_color_max(df):
    pytest.importorskip("plotly")
    fig = state_map.plot_state_map(df, metric="median_days", color_max=2)
    assert fig.data[0].zmax == 2
    assert list(fig.data[0].z) == [1.0, 3.0]  # real values are kept
    assert "capped" in fig.data[0].colorbar.title.text


def test_plot_state_map_no_matching_plans(df):
    pytest.importorskip("plotly")
    with pytest.raises(ValueError):
        state_map.plot_state_map(df, insurers="Nobody")


def test_real_table_every_value_inside_plan_range():
    """On the real combined table, each state's value lies between its plans."""
    if not RESULTS_CSV.exists():
        pytest.skip(f"{RESULTS_CSV} not found")
    df = pd.read_csv(RESULTS_CSV)
    for metric in state_map.METRICS:
        summary = state_map.state_summary(df, metric=metric)
        assert set(summary["state"]) <= set(state_map.STATE_NAMES), metric
        assert (summary["value"] >= summary["min"] - 1e-9).all(), metric
        assert (summary["value"] <= summary["max"] + 1e-9).all(), metric
