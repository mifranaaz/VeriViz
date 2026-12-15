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


def test_health_and_frontend_served():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    root = client.get("/")
    assert root.status_code == 200
    assert "VeriViz" in root.text
    assert "ChartCheck" in root.text

    css = client.get("/static/css/styles.css")
    assert css.status_code == 200
    assert "#F7F8F5" in css.text


def test_csv_upload_preview_and_column_detection():
    csv_data = b"Quarter,Revenue,Margin\nQ1,50,12%\nQ2,55,14%\n"
    resp = client.post(
        "/api/upload-csv",
        files={"file": ("sales.csv", csv_data, "text/csv")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["filename"] == "sales.csv"
    assert data["row_count"] == 2
    assert data["headers"] == ["Quarter", "Revenue", "Margin"]
    assert data["suggested_x"] == "Quarter"
    assert data["suggested_y"] == "Revenue"
    assert data["suggested_pct"] == "Margin"


def test_sample_load_and_chart_configuration_rendering_payload():
    samples_resp = client.get("/api/samples")
    assert samples_resp.status_code == 200
    samples = samples_resp.json()
    assert len(samples) >= 4

    load_resp = client.post("/api/samples/truncated_sales_misleading.csv")
    assert load_resp.status_code == 200
    ds = load_resp.json()
    assert ds["row_count"] == 4

    analyze_resp = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds["dataset_id"],
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "y_min": 45,
                "y_max": 56,
                "inverted_axis": True,
                "dual_axis": False,
                "is_3d": True,
                "first_row": 2,
                "last_row": 4,
            },
        },
    )
    assert analyze_resp.status_code == 200
    res = analyze_resp.json()
    assert res["shown_rows"] == 3
    assert res["total_rows"] == 4
    orig = res["original_chart"]
    assert orig["chart_type"] == "bar"
    assert orig["labels"] == ["Q2 2025", "Q3 2025", "Q4 2025"]
    assert orig["values"] == [51.5, 53.2, 55.0]
    assert orig["y_min"] == 45.0
    assert orig["y_max"] == 56.0
    assert orig["inverted_axis"] is True
    assert orig["is_3d"] is True


def test_upload_rejects_empty_header_only_and_binary_files():
    empty_resp = client.post(
        "/api/upload-csv",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_resp.status_code == 400
    assert "empty" in empty_resp.json()["detail"].lower()

    header_only = client.post(
        "/api/upload-csv",
        files={"file": ("headers.csv", b"A,B,C\n", "text/csv")},
    )
    assert header_only.status_code == 400
    assert "no data rows" in header_only.json()["detail"].lower()

    binary_resp = client.post(
        "/api/upload-csv",
        files={"file": ("bad.csv", b"\x00\x01\x02\x03", "text/csv")},
    )
    assert binary_resp.status_code == 400


def test_rejects_text_and_missing_values_in_numeric_column():
    bad_csv = b"Item,Amount\nA,10\nB,not_a_num\nC,30\n"
    up1 = client.post("/api/upload-csv", files={"file": ("text.csv", bad_csv, "text/csv")})
    assert up1.status_code == 200
    ds_id = up1.json()["dataset_id"]

    res1 = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {"chart_type": "bar", "x_column": "Item", "y_column": "Amount"},
        },
    )
    assert res1.status_code == 400
    assert "non-numeric text" in res1.json()["detail"].lower()
    assert "not_a_num" in res1.json()["detail"]

    missing_csv = b"Item,Amount\nA,10\nB,\nC,30\n"
    up2 = client.post("/api/upload-csv", files={"file": ("missing.csv", missing_csv, "text/csv")})
    assert up2.status_code == 200
    ds2_id = up2.json()["dataset_id"]

    res2 = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds2_id,
            "settings": {"chart_type": "bar", "x_column": "Item", "y_column": "Amount"},
        },
    )
    assert res2.status_code == 400
    assert "missing value" in res2.json()["detail"].lower()


def test_rejects_invalid_window_and_axis_bounds():
    up = client.post("/api/samples/truncated_sales_misleading.csv")
    ds_id = up.json()["dataset_id"]

    bad_window = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "first_row": 4,
                "last_row": 2,
            },
        },
    )
    assert bad_window.status_code == 400

    bad_axes = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "y_min": 60,
                "y_max": 50,
            },
        },
    )
    assert bad_axes.status_code == 400
