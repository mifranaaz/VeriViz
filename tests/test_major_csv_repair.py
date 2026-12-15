import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from app.repair_storage import repair_storage
from app.state import store
from main import app

client = TestClient(app)
TEST_CSV_PATH = Path(__file__).resolve().parent.parent / "sample_data" / "veriviz_error_test_dataset.csv"


def _parse_csv_text(text: str) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(text)))
    return rows[0], rows[1:]


def test_major_csv_auto_repair_end_to_end_pipeline():
    store.reset()
    original_bytes = TEST_CSV_PATH.read_bytes()

    with open(TEST_CSV_PATH, "rb") as f:
        resp = client.post(
            "/api/repair-csv",
            files={"file": ("veriviz_error_test_dataset.csv", f, "text/csv")},
        )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    raw_json_str = resp.text

    # 1. Verify no local filesystem paths leak in API payload
    assert "veriviz_repair_jobs" not in raw_json_str
    assert "C:\\" not in raw_json_str
    assert "c:\\" not in raw_json_str

    # 2. Check core counts and honest scoring
    assert data["original_record_count"] == 14
    assert data["corrected_record_count"] == 11  # 14 - 1 exact dup - 2 unrecoverable (error_text, 2025-02-30)
    assert data["issues_detected_count"] >= 8
    assert data["issues_auto_fixed_count"] >= 6
    assert data["issues_requiring_review_count"] >= 4
    assert data["data_quality_after"] > data["data_quality_before"]
    assert data["data_quality_after"] < 100.0  # honest: review items remain
    assert data["validation_after"]["reopen_verified"] is True
    assert data["validation_after"]["duplicate_rows"] == 0
    assert data["validation_after"]["invalid_dates"] == 0
    assert data["validation_after"]["invalid_data_types"] == 0
    assert data["validation_after"]["inconsistent_categories"] == 0

    files = data["files"]
    assert files["cleaned_csv_filename"] == "veriviz_cleaned_dataset.csv"
    assert files["correction_report_filename"] == "veriviz_correction_report.pdf"
    assert files["change_log_filename"] == "veriviz_change_log.csv"
    assert files["review_required_filename"] == "veriviz_review_required.csv"

    # 3. Download & verify veriviz_cleaned_dataset.csv
    dl_clean = client.get(files["cleaned_csv_url"])
    assert dl_clean.status_code == 200
    assert "veriviz_cleaned_dataset.csv" in dl_clean.headers.get("content-disposition", "")
    headers, cleaned_rows = _parse_csv_text(dl_clean.text)
    assert headers == ["Record_Date", "Region", "Sales_USD", "Growth_Pct", "Units_Sold"]
    assert len(cleaned_rows) == 11

    dates = [r[0] for r in cleaned_rows]
    regions = [r[1] for r in cleaned_rows]
    sales = [r[2] for r in cleaned_rows]
    growth = [r[3] for r in cleaned_rows]
    units = [r[4] for r in cleaned_rows]

    # Dates normalized to ISO YYYY-MM-DD; invalid date removed
    assert "2025-01-12" in dates
    assert "2025-01-26" in dates
    assert "2025-02-30" not in dates
    assert dates.count("2025-01-12") == 1  # exact duplicate dropped

    # Standardized categories; cleaned currency & imputed Sales_USD for 2025-01-19
    assert set(regions) <= {"North", "South", "East", "West"}
    assert "error_text" not in sales
    assert all(s != "" for s in sales)
    assert "1200.5" in sales
    assert "980" in sales

    # Review items preserved honestly rather than silently replaced with fake numbers
    assert "145%" in growth or "145" in growth
    assert "-12" in units
    assert "98500" in sales

    # 4. Download & verify veriviz_correction_report.pdf
    dl_pdf = client.get(files["correction_report_url"])
    assert dl_pdf.status_code == 200
    assert dl_pdf.headers.get("content-type") == "application/pdf"
    assert dl_pdf.content.startswith(b"%PDF-")
    assert len(dl_pdf.content) > 5000

    # 5. Download & verify veriviz_change_log.csv
    dl_log = client.get(files["change_log_url"])
    assert dl_log.status_code == 200
    log_headers, log_rows = _parse_csv_text(dl_log.text)
    assert log_headers == [
        "Row_ID",
        "Column_Name",
        "Original_Value",
        "New_Value",
        "Issue_Category",
        "Correction_Method",
        "Reason",
    ]
    assert len(log_rows) >= 6
    categories = {row[4] for row in log_rows}
    assert "Date Standardization" in categories
    assert "Inconsistent Category" in categories
    assert "Duplicate Record" in categories

    # 6. Download & verify veriviz_review_required.csv
    dl_rev = client.get(files["review_required_url"])
    assert dl_rev.status_code == 200
    rev_headers, rev_rows = _parse_csv_text(dl_rev.text)
    assert "Flagged_Value" in rev_headers
    rev_vals = {r[rev_headers.index("Flagged_Value")] for r in rev_rows}
    assert "error_text" in rev_vals
    assert "2025-02-30" in rev_vals
    assert "145%" in rev_vals
    assert "-12" in rev_vals
    assert "98500" in rev_vals

    # 7. Verify original uploaded file untouched
    assert TEST_CSV_PATH.read_bytes() == original_bytes
    assert repair_storage._bundles[data["repair_id"]].original_path.read_bytes() == original_bytes

    # 8. Zero re-upload integration with existing VeriViz modules using cleaned_dataset_id
    cid = data["cleaned_dataset_id"]
    analyze_res = client.post(
        "/api/analyze",
        json={
            "dataset_id": cid,
            "settings": {
                "chart_type": "bar",
                "x_column": "Record_Date",
                "y_column": "Sales_USD",
                "y_min": 0,
                "first_row": 1,
                "last_row": 11,
            },
            "title": "Cleaned Regional Sales",
        },
    )
    assert analyze_res.status_code == 200, analyze_res.text
    analysis_json = analyze_res.json()
    assert len(analysis_json["honest_chart"]["values"]) == 11

    sim_res = client.post(
        "/api/simulate",
        json={
            "dataset_id": cid,
            "settings": {
                "chart_type": "bar",
                "x_column": "Record_Date",
                "y_column": "Sales_USD",
                "y_min": 0,
                "first_row": 1,
                "last_row": 11,
            },
            "sim_y_min": 500,
        },
    )
    assert sim_res.status_code == 200

    rec_res = client.post(f"/api/recommend/{cid}")
    assert rec_res.status_code == 200
    assert len(rec_res.json()["recommendations"]) >= 1

    unc_res = client.post(f"/api/uncertainty/{cid}?y_column=Sales_USD")
    assert unc_res.status_code == 200
    assert unc_res.json()["sample_size"] == 11

    get_res = client.get(f"/api/repair/{data['repair_id']}")
    assert get_res.status_code == 200


def test_repair_existing_dataset_and_sample_routes():
    store.reset()
    with open(TEST_CSV_PATH, "rb") as f:
        up = client.post(
            "/api/upload-csv",
            files={"file": ("veriviz_error_test_dataset.csv", f, "text/csv")},
        )
    assert up.status_code == 200
    did = up.json()["dataset_id"]

    repair_ds = client.post(f"/api/repair-dataset/{did}")
    assert repair_ds.status_code == 200
    assert repair_ds.json()["original_record_count"] == 14

    repair_sample = client.post("/api/repair-sample/veriviz_error_test_dataset.csv")
    assert repair_sample.status_code == 200
    assert repair_sample.json()["validation_after"]["reopen_verified"] is True


def test_repair_security_and_invalid_inputs():
    # Path traversal and invalid IDs rejected safely
    bad_id = client.get("/api/repair/not_a_valid_id/download/cleaned_csv")
    assert bad_id.status_code == 400

    bad_key = client.get("/api/repair/abcdef123456/download/etc_passwd")
    assert bad_key.status_code == 400

    missing_job = client.get("/api/repair/abcdef123456/download/cleaned_csv")
    assert missing_job.status_code == 404

    empty_up = client.post("/api/repair-csv", files={"file": ("empty.csv", b"", "text/csv")})
    assert empty_up.status_code == 400

    bad_ext = client.post("/api/repair-csv", files={"file": ("notes.txt", b"a,b\n1,2\n", "text/plain")})
    assert bad_ext.status_code == 400
