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


def test_recommendations_adapt_to_dataset_schema_and_exclude_unsuitable_pie():
    # Rich dataset with Date, Region (8 categories -> >6 unsuitable for pie), Spend, Revenue, Margin
    rows = [
        "Date,Region,Spend,Revenue,Margin",
        "2025-01-01,North,10,100,12",
        "2025-02-01,South,12,115,14",
        "2025-03-01,East,15,130,15",
        "2025-04-01,West,18,148,17",
        "2025-05-01,Central,20,160,19",
        "2025-06-01,Coastal,22,174,21",
        "2025-07-01,Metro,25,190,22",
        "2025-08-01,Rural,28,205,24",
    ]
    up = client.post(
        "/api/upload-csv",
        files={"file": ("multi.csv", "\n".join(rows).encode("utf-8"), "text/csv")},
    ).json()

    rec_resp = client.post(f"/api/recommend/{up['dataset_id']}")
    assert rec_resp.status_code == 200
    data = rec_resp.json()
    types = {r["chart_type"] for r in data["recommendations"]}
    assert {"line", "area", "bar", "scatter", "histogram", "box", "heatmap"}.issubset(types)
    assert "pie" not in types and "donut" not in types
    assert any("pie/donut" in n.lower() for n in data["unsuitable_notes"])

    scatter = next(r for r in data["recommendations"] if r["chart_type"] == "scatter")
    assert scatter["chart_spec"]["pearson_r"] > 0.9

    # Clean 3-category non-time dataset allows Donut recommendation
    pie_ds = client.post("/api/samples/honest_market_share_pie.csv").json()
    pie_recs = client.post(f"/api/recommend/{pie_ds['dataset_id']}").json()
    assert any(r["chart_type"] == "donut" for r in pie_recs["recommendations"])


def test_uncertainty_analyzer_computes_ci_outliers_missingness_and_withholds_small_n():
    # Dataset with missing cell and an extreme outlier
    csv_text = "\n".join(
        [
            "Item,Measurement",
            "S1,10",
            "S2,11",
            "S3,12",
            "S4,",
            "S5,10.5",
            "S6,11.5",
            "S7,12.2",
            "S8,11.8",
            "S9,10.9",
            "S10,95.0",
        ]
    )
    up = client.post(
        "/api/upload-csv",
        files={"file": ("samples.csv", csv_text.encode("utf-8"), "text/csv")},
    ).json()

    unc = client.post(f"/api/uncertainty/{up['dataset_id']}?y_column=Measurement&x_column=Item")
    assert unc.status_code == 200, unc.text
    u = unc.json()
    assert u["sample_size"] == 9
    assert u["total_rows"] == 10
    assert u["missing_count"] == 1
    assert u["completeness_pct"] == pytest.approx(90.0)
    assert u["sufficient_for_stats"] is True
    assert u["ci_95_lower"] is not None and u["ci_95_upper"] is not None
    assert u["margin_of_error"] > 0
    assert any(o["value"] == 95.0 for o in u["outliers"])
    assert any("small sample" in w.lower() or "n = 9" in w.lower() for w in u["warnings"])

    # n = 3 -> CI must be withheld honestly
    tiny = client.post(
        "/api/upload-csv",
        files={"file": ("tiny.csv", b"Item,Val\nA,10\nB,12\nC,14\n", "text/csv")},
    ).json()
    u_tiny = client.post(f"/api/uncertainty/{tiny['dataset_id']}?y_column=Val").json()
    assert u_tiny["sufficient_for_stats"] is True
    assert u_tiny["ci_95_lower"] is None
    assert u_tiny["margin_of_error"] is None
    assert "withheld" in u_tiny["ci_method_note"].lower()

    # n = 1 -> insufficient for variability stats
    one = client.post(
        "/api/upload-csv",
        files={"file": ("one.csv", b"Item,Val\nA,10\n", "text/csv")},
    ).json()
    u_one = client.post(f"/api/uncertainty/{one['dataset_id']}?y_column=Val").json()
    assert u_one["sufficient_for_stats"] is False
