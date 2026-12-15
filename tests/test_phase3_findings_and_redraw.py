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


def test_honest_redraw_fixes_truncation_inversion_3d_and_uneven_dates():
    sample = client.post("/api/samples/uneven_timeline_misleading.csv").json()
    resp = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": {
                "chart_type": "line",
                "x_column": "Date",
                "y_column": "Adoption_Index",
                "y_min": 15,
                "inverted_axis": True,
                "is_3d": True,
            },
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    hon = data["honest_chart"]
    assert hon["y_min"] == 0.0
    assert hon["inverted_axis"] is False
    assert hon["is_3d"] is False
    assert hon["x_scale_type"] == "linear"
    assert hon["x_origin_iso"] == "2014-01-01"
    assert len(hon["x_numeric_or_time"]) == 4
    assert any("baseline" in c.lower() for c in data["corrections_applied"])
    assert any("linear scale" in c.lower() for c in data["corrections_applied"])


def test_pie_130_percent_redraws_as_honest_bar_and_mismatch_recomputes_shares():
    pie_sample = client.post("/api/samples/pie_over_100_misleading.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": pie_sample["dataset_id"],
            "settings": {
                "chart_type": "pie",
                "x_column": "Segment",
                "y_column": "Declared_Share",
                "values_are_percentages": True,
            },
        },
    ).json()
    assert res["honest_chart"]["chart_type"] == "bar"
    assert res["honest_chart"]["y_min"] == 0.0

    # Mismatched stated percentages with valid raw values -> honest pie recomputes value/total
    up = client.post(
        "/api/upload-csv",
        files={"file": ("mix.csv", b"Cat,Qty,Stated\nA,300,80%\nB,100,20%\n", "text/csv")},
    ).json()
    res2 = client.post(
        "/api/analyze",
        json={
            "dataset_id": up["dataset_id"],
            "settings": {
                "chart_type": "pie",
                "x_column": "Cat",
                "y_column": "Qty",
                "declared_pct_column": "Stated",
            },
        },
    ).json()
    assert res2["honest_chart"]["chart_type"] == "pie"
    assert res2["honest_chart"]["values"] == [75.0, 25.0]


def test_downloadable_reports_and_real_stats_history():
    # Initially 0 charts analyzed
    stats0 = client.get("/api/stats").json()
    assert stats0["charts_analyzed"] == 0

    # Run 1 misleading + 1 honest
    s1 = client.post("/api/samples/truncated_sales_misleading.csv").json()
    a1 = client.post(
        "/api/analyze",
        json={
            "dataset_id": s1["dataset_id"],
            "title": "Misleading Q1-Q4",
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "y_min": 45,
            },
        },
    ).json()
    assert a1["status"] == "issues_detected"

    s2 = client.post("/api/samples/honest_revenue_quarterly.csv").json()
    a2 = client.post(
        "/api/analyze",
        json={
            "dataset_id": s2["dataset_id"],
            "title": "Honest Monthly",
            "settings": {
                "chart_type": "bar",
                "x_column": "Month",
                "y_column": "Revenue_USD",
                "y_min": 0,
            },
        },
    ).json()
    assert a2["status"] == "verified"
    assert a2["status_message"] == "No issues found by these checks"
    assert a2["integrity_score"] == 100

    # Verify stats reflect real runs
    stats = client.get("/api/stats").json()
    assert stats["charts_analyzed"] == 2
    assert stats["verified_charts"] == 1
    assert stats["detected_issues"] == len(a1["findings"])

    # Verify history
    history = client.get("/api/history").json()
    assert len(history) == 2
    assert history[0]["analysis_id"] == a2["analysis_id"]

    # Verify HTML and JSON report downloads
    html_resp = client.get(f"/api/report/{a1['analysis_id']}/html")
    assert html_resp.status_code == 200
    assert "text/html" in html_resp.headers["content-type"]
    assert "attachment;" in html_resp.headers["content-disposition"]
    assert "10.00" in html_resp.text
    assert "<svg" in html_resp.text

    json_resp = client.get(f"/api/report/{a1['analysis_id']}/json")
    assert json_resp.status_code == 200
    assert json_resp.json()["analysis_id"] == a1["analysis_id"]

    # Delete history item
    del_resp = client.delete(f"/api/history/{a1['analysis_id']}")
    assert del_resp.status_code == 200
    assert client.get("/api/stats").json()["charts_analyzed"] == 1
