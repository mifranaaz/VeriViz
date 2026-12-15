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


def test_accessibility_audit_wcag_contrast_pie_and_auto_improve():
    pie_ds = client.post("/api/samples/honest_market_share_pie.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": pie_ds["dataset_id"],
            "settings": {
                "chart_type": "pie",
                "x_column": "Category",
                "y_column": "Units_Sold",
                "declared_pct_column": "Declared_Share",
            },
        },
    ).json()

    acc = res["accessibility"]
    assert acc is not None
    assert acc["accessibility_score"] < 100
    issue_ids = {i["id"] for i in acc["issues"]}
    assert "acc_graphic_contrast" in issue_ids  # #B8DCD4 pastel slice fails 3.0:1
    assert "acc_color_alone" in issue_ids
    assert "acc_alt_text" in issue_ids
    assert acc["suggested_alt_text"]
    assert acc["plain_language_description"]

    # Apply automated accessibility improvements
    improved = client.post(f"/api/accessibility/improve/{res['analysis_id']}").json()
    assert improved["accessibility_score"] > acc["accessibility_score"]
    assert improved["accessibility_score"] == 100
    assert all(sw["passes_graphic_3_1"] for sw in improved["palette_audits"])

    stats = client.get("/api/stats").json()
    assert stats["average_accessibility_score"] == acc["accessibility_score"]


def test_accessibility_audit_bar_chart_ticks_and_units():
    sample = client.post("/api/samples/honest_revenue_quarterly.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "title": "Monthly Revenue (USD)",
            "settings": {
                "chart_type": "bar",
                "x_column": "Month",
                "y_column": "Revenue_USD",
                "y_min": 0,
            },
        },
    ).json()
    acc = res["accessibility"]
    assert acc["accessibility_score"] >= 70
    assert any("title provided" in p.lower() for p in acc["passed_checks"])
    assert any("units clearly indicated" in p.lower() for p in acc["passed_checks"])
