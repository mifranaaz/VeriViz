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


def test_ocr_edited_table_runs_full_python_checks():
    table_resp = client.post(
        "/api/dataset-from-table",
        json={
            "filename": "ocr_corrected_chart.csv",
            "headers": ["Quarter", "Revenue"],
            "rows": [
                ["Q1", "50"],
                ["Q2", "55"],
            ],
            "source": "ocr_table",
        },
    )
    assert table_resp.status_code == 200
    preview = table_resp.json()
    assert preview["source"] == "ocr_table"
    assert preview["row_count"] == 2

    analyze = client.post(
        "/api/analyze",
        json={
            "dataset_id": preview["dataset_id"],
            "settings": {
                "chart_type": "bar",
                "x_column": "Quarter",
                "y_column": "Revenue",
                "y_min": 45,
            },
        },
    )
    assert analyze.status_code == 200
    data = analyze.json()
    lf = next(f for f in data["findings"] if f["id"] == "lie_factor")
    assert lf["evidence"]["lie_factor"] == pytest.approx(10.0)


def test_ocr_table_rejects_empty_rows_and_corrupted_text():
    empty_resp = client.post(
        "/api/dataset-from-table",
        json={"headers": ["Label", "Value"], "rows": [], "source": "ocr_table"},
    )
    assert empty_resp.status_code == 400

    bad_text = client.post(
        "/api/dataset-from-table",
        json={
            "headers": ["Label", "Value"],
            "rows": [["Q1", "50"], ["Q2", "fifty-five"]],
            "source": "ocr_table",
        },
    )
    assert bad_text.status_code == 200
    ds_id = bad_text.json()["dataset_id"]

    analyze = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds_id,
            "settings": {"chart_type": "bar", "x_column": "Label", "y_column": "Value"},
        },
    )
    assert analyze.status_code == 400
    assert "fifty-five" in analyze.json()["detail"]
