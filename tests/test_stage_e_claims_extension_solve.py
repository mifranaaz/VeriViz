from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.state import store
from main import app


@pytest.fixture(autouse=True)
def clean_store():
    store.reset()
    yield
    store.reset()


client = TestClient(app)


def test_claim_extractor_classifies_all_four_verdicts():
    # 1. Verified: 100 -> 170 is +70%, n=12, no causation
    honest = client.post("/api/samples/honest_revenue_quarterly.csv").json()
    res_v = client.post(
        "/api/analyze",
        json={
            "dataset_id": honest["dataset_id"],
            "title": "Sales increased by 70%",
            "settings": {"chart_type": "line", "x_column": "Month", "y_column": "Revenue_USD", "y_min": 0},
        },
    ).json()
    assert res_v["extracted_claims"][0]["verdict"] == "Verified"

    # 2. Partially supported: matches +70% numerically, but asserts causation
    res_p = client.post(
        f"/api/verify-claim-text/{honest['dataset_id']}",
        data={"claim_text": "Revenue increased by 70% because of our new launch"},
    )
    assert res_p.status_code == 200
    assert res_p.json()[0]["verdict"] == "Partially supported"

    # 3. Contradicted: "Sales increased by 80%" when data went 50 -> 55 (+10%)
    mis = client.post("/api/samples/truncated_sales_misleading.csv").json()
    res_c = client.post(
        "/api/analyze",
        json={
            "dataset_id": mis["dataset_id"],
            "claim_text": "Sales increased by 80%",
            "settings": {"chart_type": "bar", "x_column": "Period", "y_column": "Revenue_Millions", "y_min": 45},
        },
    ).json()
    assert res_c["extracted_claims"][0]["verdict"] == "Contradicted"
    assert any(f["id"].startswith("claim_text_contradicted") for f in res_c["findings"])

    # 4. Insufficient evidence: n=3 (< 5)
    tiny = client.post(
        "/api/upload-csv",
        files={"file": ("tiny.csv", b"Period,Val\nP1,10\nP2,15\nP3,20\n", "text/csv")},
    ).json()
    res_i = client.post(
        f"/api/verify-claim-text/{tiny['dataset_id']}",
        data={"claim_text": "Val increased by 100% from P1 to P3"},
    ).json()
    assert res_i[0]["verdict"] == "Insufficient evidence"


def test_simulator_data_ranges_recommendations_why_better_uncertainty_and_solve():
    cherry = client.post("/api/samples/cherry_picked_growth.csv").json()
    sim = client.post(
        "/api/simulate",
        json={
            "dataset_id": cherry["dataset_id"],
            "settings": {
                "chart_type": "line",
                "x_column": "Month",
                "y_column": "Active_Users_Thousands",
                "y_min": 0,
            },
            "sim_first_row": 4,
            "sim_last_row": 8,
            "sim_y_min": 0,
            "sim_y_max": 130,
        },
    )
    assert sim.status_code == 200, sim.text
    s = sim.json()
    assert s["sim_first_row"] == 4
    assert s["sim_last_row"] == 8
    assert s["simulated_slope"] > 0
    assert s["full_dataset_slope"] < 0

    # Full analysis -> check why_better_than_current, uncertainty solutions, and /api/solve
    an = client.post(
        "/api/analyze",
        json={
            "dataset_id": cherry["dataset_id"],
            "settings": {
                "chart_type": "bar",
                "x_column": "Month",
                "y_column": "Active_Users_Thousands",
                "y_min": 65,
                "first_row": 4,
                "last_row": 8,
            },
        },
    ).json()
    assert an["uncertainty"]["why_error_occurred"]
    assert len(an["uncertainty"]["recommended_solutions"]) >= 1
    assert any(r["why_better_than_current"] for r in an["recommendations"]["recommendations"])

    solved = client.post(f"/api/solve/{an['analysis_id']}")
    assert solved.status_code == 200
    sv = solved.json()
    assert sv["solved"] is True
    assert sv["accessibility"]["accessibility_score"] == 100
    assert sv["honest_chart"]["annotation_note"]

    pdf_resp = client.get(f"/api/report/{sv['analysis_id']}/pdf")
    assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF-")


def test_browser_extension_inspect_endpoint_cors_and_manifest_assets():
    img = Image.new("RGB", (600, 320), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([80, 90, 160, 260], fill=(71, 127, 120))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    resp = client.post(
        "/api/extension/inspect",
        headers={"Origin": "chrome-extension://abcdefghijklmnop"},
        json={
            "image_data_url": data_url,
            "filename": "web_chart.png",
            "page_url": "https://example.com/article",
            "page_title": "Market Update",
            "caption_text": "Sales increased by 80%",
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("access-control-allow-origin") == "chrome-extension://abcdefghijklmnop"
    body = resp.json()
    img_id = body["image_analysis"]["image_id"]
    assert body["workbench_url"] == f"/?image_id={img_id}"

    fetch_img = client.get(f"/api/images/{img_id}")
    assert fetch_img.status_code == 200
    assert fetch_img.json()["image_id"] == img_id

    # Verify browser_extension files & manifest integrity
    ext_dir = Path(__file__).resolve().parent.parent / "browser_extension"
    manifest = json.loads((ext_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    for icon_path in manifest["icons"].values():
        assert (ext_dir / icon_path).is_file()
    for asset in ("content.js", "popup.html", "popup.css", "popup.js"):
        assert (ext_dir / asset).is_file()
