from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.checks.axis_checks import compute_lie_factor
from app.state import store
from main import app


@pytest.fixture(autouse=True)
def clean_store():
    store.reset()
    yield
    store.reset()


client = TestClient(app)


def _upload_and_analyze(csv_text: str, settings: dict) -> dict:
    up = client.post(
        "/api/upload-csv",
        files={"file": ("test.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 200, up.text
    ds_id = up.json()["dataset_id"]
    resp = client.post("/api/analyze", json={"dataset_id": ds_id, "settings": settings})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- Check 1: Truncated Axis ---
def test_check1_truncated_bar_high_vs_line_warning_vs_honest():
    csv_text = "Period,Val\nQ1,50\nQ2,55\n"

    # Honest bar at y_min=0
    honest = _upload_and_analyze(
        csv_text,
        {"chart_type": "bar", "x_column": "Period", "y_column": "Val", "y_min": 0},
    )
    assert honest["findings"] == []
    assert honest["status_message"] == "No issues found by these checks"

    # Misleading bar with y_min=45 -> HIGH severity
    bar_res = _upload_and_analyze(
        csv_text,
        {"chart_type": "bar", "x_column": "Period", "y_column": "Val", "y_min": 45},
    )
    f1_bar = next(f for f in bar_res["findings"] if f["id"] == "truncated_axis")
    assert f1_bar["severity"] == "HIGH"

    # Line chart with y_min=45 -> WARNING severity with reason
    line_res = _upload_and_analyze(
        csv_text,
        {"chart_type": "line", "x_column": "Period", "y_column": "Val", "y_min": 45},
    )
    f1_line = next(f for f in line_res["findings"] if f["id"] == "truncated_axis")
    assert f1_line["severity"] == "WARNING"
    assert "fluctuations" in f1_line["impact"].lower() or "baseline" in f1_line["impact"].lower()


# --- Check 2: Lie Factor ---
def test_check2_lie_factor_exact_10_and_honest_1():
    res = compute_lie_factor(50.0, 55.0, 45.0)
    assert res["computable"] is True
    assert res["lie_factor"] == pytest.approx(10.0)

    # Full API check on values 50 and 55 with y_min 45
    api_res = _upload_and_analyze(
        "Item,Score\nA,50\nB,55\n",
        {"chart_type": "bar", "x_column": "Item", "y_column": "Score", "y_min": 45},
    )
    lf_finding = next(f for f in api_res["findings"] if f["id"] == "lie_factor")
    assert lf_finding["evidence"]["lie_factor"] == pytest.approx(10.0)
    assert "10.00" in lf_finding["evidence_text"]

    # Honest y_min = 0 gives lie factor 1.0 -> not flagged
    honest = compute_lie_factor(50.0, 55.0, 0.0)
    assert honest["computable"] is True
    assert honest["lie_factor"] == pytest.approx(1.0)


def test_check2_lie_factor_uncomputable_edge_cases_explain_why():
    zero_case = compute_lie_factor(0.0, 55.0, 0.0)
    assert zero_case["computable"] is False
    assert "positive" in zero_case["reason"].lower()

    neg_case = compute_lie_factor(-10.0, 20.0, -20.0)
    assert neg_case["computable"] is False
    assert "positive" in neg_case["reason"].lower()

    equal_case = compute_lie_factor(50.0, 50.0, 0.0)
    assert equal_case["computable"] is False
    assert "equal" in equal_case["reason"].lower()

    clipped_case = compute_lie_factor(40.0, 55.0, 45.0)
    assert clipped_case["computable"] is False
    assert "45" in clipped_case["reason"]

    # Ensure API does not crash on zeros/negatives
    zero_api = _upload_and_analyze(
        "Item,Score\nA,0\nB,25\n",
        {"chart_type": "bar", "x_column": "Item", "y_column": "Score", "y_min": 0},
    )
    assert zero_api["findings"] == []
    assert any("Not computable" in p for p in zero_api["passed_checks"])


# --- Check 3: Pie Chart ---
def test_check3_pie_130_percent_and_mismatch_and_negatives_and_honest():
    # Exact required test: 60%, 45%, 25% -> flagged as totalling 130%
    pie_130 = _upload_and_analyze(
        "Segment,Share\nEnterprise,60%\nMidMarket,45%\nConsumer,25%\n",
        {"chart_type": "pie", "x_column": "Segment", "y_column": "Share"},
    )
    total_finding = next(f for f in pie_130["findings"] if f["id"] == "pie_total_invalid")
    assert total_finding["severity"] == "HIGH"
    assert total_finding["evidence"]["declared_total"] == pytest.approx(130.0)
    assert "130%" in total_finding["evidence_text"]

    # Stated percentages mismatching value/total
    pie_mismatch = _upload_and_analyze(
        "Segment,Count,Stated\nA,100,80%\nB,100,20%\n",
        {
            "chart_type": "pie",
            "x_column": "Segment",
            "y_column": "Count",
            "declared_pct_column": "Stated",
        },
    )
    mismatch_finding = next(f for f in pie_mismatch["findings"] if f["id"] == "pie_percentage_mismatch")
    assert mismatch_finding["severity"] == "HIGH"
    assert len(mismatch_finding["evidence"]["mismatches"]) == 2

    # Negative value in pie chart
    pie_neg = _upload_and_analyze(
        "Segment,Amount\nA,70\nB,-10\nC,40\n",
        {"chart_type": "pie", "x_column": "Segment", "y_column": "Amount"},
    )
    neg_finding = next(f for f in pie_neg["findings"] if f["id"] == "pie_negative")
    assert neg_finding["severity"] == "HIGH"

    # Honest pie chart (matching sample)
    honest_sample = client.post("/api/samples/honest_market_share_pie.csv").json()
    honest_pie = client.post(
        "/api/analyze",
        json={
            "dataset_id": honest_sample["dataset_id"],
            "settings": {
                "chart_type": "pie",
                "x_column": "Category",
                "y_column": "Units_Sold",
                "declared_pct_column": "Declared_Share",
            },
        },
    ).json()
    assert honest_pie["findings"] == []
    assert honest_pie["status_message"] == "No issues found by these checks"


# --- Check 4: Uneven Intervals ---
def test_check4_uneven_numeric_and_date_vs_honest_monthly_and_category():
    uneven_num = _upload_and_analyze(
        "Year,Val\n2010,10\n2011,14\n2018,45\n2025,80\n",
        {"chart_type": "line", "x_column": "Year", "y_column": "Val", "y_min": 0},
    )
    f4_num = next(f for f in uneven_num["findings"] if f["id"] == "uneven_intervals")
    assert f4_num["evidence"]["min_gap"] == pytest.approx(1.0)
    assert f4_num["evidence"]["max_gap"] == pytest.approx(7.0)

    uneven_date = _upload_and_analyze(
        "Date,Val\n2023-01-01,10\n2023-01-15,18\n2024-06-01,60\n",
        {"chart_type": "line", "x_column": "Date", "y_column": "Val", "y_min": 0},
    )
    assert any(f["id"] == "uneven_intervals" for f in uneven_date["findings"])

    # Honest monthly calendar dates (28/29/30/31 days should NOT false-positive!)
    honest_monthly = _upload_and_analyze(
        "Month,Val\n2025-01-01,10\n2025-02-01,20\n2025-03-01,30\n2025-04-01,40\n",
        {"chart_type": "line", "x_column": "Month", "y_column": "Val", "y_min": 0},
    )
    assert honest_monthly["findings"] == []

    # Honest categorical labels
    honest_cat = _upload_and_analyze(
        "Region,Val\nNorth,10\nSouth,20\nEast,30\n",
        {"chart_type": "bar", "x_column": "Region", "y_column": "Val", "y_min": 0},
    )
    assert honest_cat["findings"] == []


# --- Check 5: Inverted Axis, Dual Axis, 3D ---
def test_check5_inverted_dual_and_3d_vs_honest():
    csv_text = "Month,Sales,Margin\nJan,100,12\nFeb,110,14\nMar,125,18\n"
    misleading = _upload_and_analyze(
        csv_text,
        {
            "chart_type": "bar",
            "x_column": "Month",
            "y_column": "Sales",
            "y2_column": "Margin",
            "y_min": 0,
            "inverted_axis": True,
            "dual_axis": True,
            "is_3d": True,
        },
    )
    ids = {f["id"] for f in misleading["findings"]}
    assert {"inverted_axis", "dual_axis", "effect_3d"}.issubset(ids)
    inv = next(f for f in misleading["findings"] if f["id"] == "inverted_axis")
    assert inv["severity"] == "HIGH"
    dual = next(f for f in misleading["findings"] if f["id"] == "dual_axis")
    assert "pearson_r" in dual["evidence"]

    honest = _upload_and_analyze(
        csv_text,
        {
            "chart_type": "bar",
            "x_column": "Month",
            "y_column": "Sales",
            "y_min": 0,
            "inverted_axis": False,
            "dual_axis": False,
            "is_3d": False,
        },
    )
    assert honest["findings"] == []
