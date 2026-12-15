from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.state import store
from main import app


@pytest.fixture(autouse=True)
def clean_store():
    store.reset()
    yield
    store.reset()


client = TestClient(app)


def _upload(csv_text: str) -> str:
    resp = client.post(
        "/api/upload-csv",
        files={"file": ("test.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    return resp.json()["dataset_id"]


def test_check6_chosen_window_direction_flip_and_slope_ratio_vs_honest():
    # Direction flip on cherry_picked_growth.csv (rows 4..8 go up, all 12 go down)
    sample = client.post("/api/samples/cherry_picked_growth.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": {
                "chart_type": "line",
                "x_column": "Month",
                "y_column": "Active_Users_Thousands",
                "y_min": 0,
                "first_row": 4,
                "last_row": 8,
            },
        },
    ).json()
    f6 = next(f for f in res["findings"] if f["id"] == "chosen_window")
    assert f6["severity"] == "HIGH"
    assert f6["evidence"]["direction_shown"] == "increasing"
    assert f6["evidence"]["direction_all"] == "decreasing"
    assert res["honest_chart"]["trendline_all"] is not None
    assert len(res["honest_chart"]["labels"]) == 12

    # Same direction but slope differs by > 2x
    ds_id = _upload("Idx,Val\n1,10\n2,11\n3,12\n4,20\n5,30\n6,40\n")
    slope_res = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {
                "chart_type": "line",
                "x_column": "Idx",
                "y_column": "Val",
                "y_min": 0,
                "first_row": 1,
                "last_row": 3,
            },
        },
    ).json()
    f6_slope = next(f for f in slope_res["findings"] if f["id"] == "chosen_window")
    assert f6_slope["evidence"]["slope_ratio"] > 2.0

    # Honest window (all rows 1..6) -> no chosen_window finding
    honest_res = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {
                "chart_type": "line",
                "x_column": "Idx",
                "y_column": "Val",
                "y_min": 0,
                "first_row": 1,
                "last_row": 6,
            },
        },
    ).json()
    assert not any(f["id"] == "chosen_window" for f in honest_res["findings"])


def test_check7_honest_claim_passes_with_correlation_and_sample_size():
    sample = client.post("/api/samples/honest_revenue_quarterly.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": {
                "chart_type": "line",
                "x_column": "Month",
                "y_column": "Revenue_USD",
                "y_min": 0,
            },
            "claim": {
                "item_a": "2025-01-01",
                "item_b": "2025-12-01",
                "direction": "increase",
                "magnitude_value": 70.0,
                "magnitude_unit": "percent",
                "claims_causation": False,
            },
        },
    ).json()
    assert res["findings"] == []
    assert res["status_message"] == "No issues found by these checks"
    assert any("r =" in p and "n = 12" in p for p in res["passed_checks"])


def test_check7_misleading_direction_percent_times_causation_and_small_sample():
    # 5 rows (< 10 points)
    ds_id = _upload("Year,Score\n2021,50\n2022,60\n2023,70\n2024,85\n2025,100\n")

    # Wrong direction, wrong % size, causal claim, n < 10
    bad_pct = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {"chart_type": "bar", "x_column": "Year", "y_column": "Score", "y_min": 0},
            "claim": {
                "item_a": "2021",
                "item_b": "2025",
                "direction": "decrease",
                "magnitude_value": 40,
                "magnitude_unit": "percent",
                "claims_causation": True,
            },
        },
    ).json()
    ids = {f["id"] for f in bad_pct["findings"]}
    assert {
        "claim_direction_mismatch",
        "claim_size_mismatch",
        "claim_causation_unsupported",
        "claim_small_sample",
    }.issubset(ids)

    cause_f = next(f for f in bad_pct["findings"] if f["id"] == "claim_causation_unsupported")
    assert "not supported by this data alone" in cause_f["impact"].lower()
    assert cause_f["evidence"]["sample_size"] == 5
    assert cause_f["evidence"]["pearson_r"] is not None

    small_f = next(f for f in bad_pct["findings"] if f["id"] == "claim_small_sample")
    assert "5" in small_f["evidence_text"]

    # Multiplier ("times") check: 50 -> 100 is 2x; claiming 4 times must fail; claiming 2 times passes magnitude
    bad_times = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {"chart_type": "bar", "x_column": "Year", "y_column": "Score", "y_min": 0},
            "claim": {
                "item_a": "2021",
                "item_b": "2025",
                "direction": "increase",
                "magnitude_value": 4,
                "magnitude_unit": "times",
                "claims_causation": False,
            },
        },
    ).json()
    assert any(f["id"] == "claim_size_mismatch" for f in bad_times["findings"])

    good_times = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {"chart_type": "bar", "x_column": "Year", "y_column": "Score", "y_min": 0},
            "claim": {
                "item_a": "2021",
                "item_b": "2025",
                "direction": "increase",
                "magnitude_value": 2,
                "magnitude_unit": "times",
                "claims_causation": False,
            },
        },
    ).json()
    assert not any(f["id"] == "claim_size_mismatch" for f in good_times["findings"])
