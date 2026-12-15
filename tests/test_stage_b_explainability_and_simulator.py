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


def test_explainability_enriches_findings_with_why_flagged_and_neutral_language():
    sample = client.post("/api/samples/truncated_sales_misleading.csv").json()
    res = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "y_min": 45,
                "y_max": 56,
            },
        },
    ).json()
    assert len(res["findings"]) >= 2
    for f in res["findings"]:
        assert f["severity_label"] in ("High", "Medium", "Low")
        assert f["confidence_level"] in ("High", "Medium", "Low")
        assert 0.0 < f["confidence_score"] <= 1.0
        why = f["why_flagged"]
        assert why is not None
        assert why["what_detected"]
        assert why["mathematical_explanation"]
        assert why["why_misleading"]
        assert why["how_to_fix"]
        # Must not accuse editorial intent
        combined = " ".join(why.values()).lower()
        assert "deliberately" not in combined
        assert "intentionally" not in combined

    # Generic column headers flag Low severity finding
    up = client.post(
        "/api/upload-csv",
        files={"file": ("generic.csv", b"Column_1,Column_2\nA,10\nB,20\n", "text/csv")},
    ).json()
    gen_res = client.post(
        "/api/analyze",
        json={
            "dataset_id": up["dataset_id"],
            "settings": {"chart_type": "bar", "x_column": "Column_1", "y_column": "Column_2", "y_min": 0},
        },
    ).json()
    lbl_f = next(f for f in gen_res["findings"] if f["id"] == "missing_labels_or_units")
    assert lbl_f["severity_label"] == "Low"


def test_truth_simulator_updates_visual_metrics_without_changing_data():
    sample = client.post("/api/samples/truncated_sales_misleading.csv").json()
    base_settings = {
        "chart_type": "bar",
        "x_column": "Period",
        "y_column": "Revenue_Millions",
        "y_min": 45,
        "y_max": 56,
    }

    # Simulate restoring baseline to 0 and setting interval step 10
    sim = client.post(
        "/api/simulate",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": base_settings,
            "sim_y_min": 0,
            "sim_y_max": 60,
            "sim_step_size": 10,
            "sim_baseline_zero": True,
            "sim_aspect_ratio": 2.2,
        },
    )
    assert sim.status_code == 200, sim.text
    s = sim.json()
    assert s["original_chart"]["values"] == [50.0, 51.5, 53.2, 55.0]
    assert s["simulated_chart"]["values"] == [50.0, 51.5, 53.2, 55.0]
    assert s["original_visual_ratio"] == pytest.approx(2.0)  # (55-45)/(50-45)
    assert s["simulated_visual_ratio"] == pytest.approx(1.1)  # 55/50
    assert s["simulated_lie_factor"] == pytest.approx(1.0)
    assert s["step_size"] == 10.0

    # Invalid simulated bounds rejected cleanly
    bad_sim = client.post(
        "/api/simulate",
        json={
            "dataset_id": sample["dataset_id"],
            "settings": base_settings,
            "sim_y_min": 60,
            "sim_y_max": 50,
        },
    )
    assert bad_sim.status_code == 400
