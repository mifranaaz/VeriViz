from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.csv_handler import MAX_FILE_BYTES, MAX_ROWS
from app.state import store
from main import app


@pytest.fixture(autouse=True)
def clean_store():
    store.reset()
    yield
    store.reset()


client = TestClient(app)


def test_very_large_file_size_and_row_limit_errors_plus_500_row_csv():
    oversized_bytes = b"A,B\n" + (b"x,1\n" * ((MAX_FILE_BYTES // 4) + 100))
    resp_big = client.post(
        "/api/upload-csv",
        files={"file": ("huge.csv", oversized_bytes, "text/csv")},
    )
    assert resp_big.status_code == 413
    assert "too large" in resp_big.json()["detail"].lower()

    # > 50,000 rows under 5MB (e.g. "a,1\n" * 50005 is ~200KB!)
    too_many_rows = ("A,B\n" + ("x,1\n" * (MAX_ROWS + 5))).encode("utf-8")
    resp_rows = client.post(
        "/api/upload-csv",
        files={"file": ("many_rows.csv", too_many_rows, "text/csv")},
    )
    assert resp_rows.status_code == 413
    assert "50,000" in resp_rows.json()["detail"]

    # Valid 500-row CSV previews 50 rows and checks all 500
    rows_500 = "\n".join(["Step,Value"] + [f"Row_{i},{100 + i}" for i in range(1, 501)])
    up_500 = client.post(
        "/api/upload-csv",
        files={"file": ("medium.csv", rows_500.encode("utf-8"), "text/csv")},
    )
    assert up_500.status_code == 200
    prev = up_500.json()
    assert prev["row_count"] == 500
    assert len(prev["preview_rows"]) == 50

    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": prev["dataset_id"],
            "settings": {"chart_type": "line", "x_column": "Step", "y_column": "Value", "y_min": 0},
        },
    )
    assert res.status_code == 200
    assert res.json()["total_rows"] == 500
    assert len(res.json()["check_limits"]) == 7


def test_zeros_negatives_and_zero_baseline_claim_handling():
    csv_neg = "Item,Profit\nJan,-15\nFeb,0\nMar,25\n"
    up = client.post("/api/upload-csv", files={"file": ("neg.csv", csv_neg.encode("utf-8"), "text/csv")}).json()

    # y_min = 0 clips -15!
    clipped = client.post(
        "/api/analyze",
        json={
            "dataset_id": up["dataset_id"],
            "settings": {"chart_type": "bar", "x_column": "Item", "y_column": "Profit", "y_min": 0},
        },
    ).json()
    assert any(f["id"] == "clipped_y_min" for f in clipped["findings"])

    # y_min = -20 includes -15 cleanly and tests percentage claim from Feb (0) without crashing
    claim_zero = client.post(
        "/api/analyze",
        json={
            "dataset_id": up["dataset_id"],
            "settings": {"chart_type": "bar", "x_column": "Item", "y_column": "Profit", "y_min": -20},
            "claim": {
                "item_a": "Feb",
                "item_b": "Mar",
                "direction": "increase",
                "magnitude_value": 50,
                "magnitude_unit": "percent",
                "claims_causation": False,
            },
        },
    )
    assert claim_zero.status_code == 200
    ids = {f["id"] for f in claim_zero.json()["findings"]}
    assert "claim_size_uncomputable" in ids


def test_semicolon_bom_csv_and_missing_claim_label_validation():
    bom_csv = "\ufeffPeriod;Score\nP1;10\nP2;20\n".encode("utf-8")
    up = client.post("/api/upload-csv", files={"file": ("euro.csv", bom_csv, "text/csv")})
    assert up.status_code == 200
    ds = up.json()
    assert ds["headers"] == ["Period", "Score"]

    bad_claim = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds["dataset_id"],
            "settings": {"chart_type": "bar", "x_column": "Period", "y_column": "Score", "y_min": 0},
            "claim": {
                "item_a": "MissingLabel",
                "item_b": "P2",
                "direction": "increase",
            },
        },
    )
    assert bad_claim.status_code == 400
    assert "MissingLabel" in bad_claim.json()["detail"]


def test_all_sample_datasets_load_and_analyze_cleanly():
    samples = client.get("/api/samples").json()
    assert len(samples) >= 6
    for s in samples:
        loaded = client.post(f"/api/samples/{s['id']}").json()
        preset = dict(s["preset_settings"])
        preset.setdefault("x_column", loaded["suggested_x"])
        preset.setdefault("y_column", loaded["suggested_y"])
        res = client.post(
            "/api/analyze",
            json={
                "dataset_id": loaded["dataset_id"],
                "settings": preset,
                "claim": s.get("preset_claim"),
            },
        )
        assert res.status_code == 200, f"Sample {s['id']} failed: {res.text}"
