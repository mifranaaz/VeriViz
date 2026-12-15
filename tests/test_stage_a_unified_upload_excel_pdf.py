from __future__ import annotations

import io
import zipfile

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


def _build_minimal_xlsx_bytes() -> bytes:
    """Create a valid minimal OOXML .xlsx file in memory with headers, strings, and numbers."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="SalesData" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">'
            "<si><t>Quarter</t></si>"
            "<si><t>Revenue</t></si>"
            "<si><t>Q1</t></si>"
            "<si><t>Q2</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>50</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>55</v></c></row>'
            "</sheetData>"
            "</worksheet>",
        )
    return buf.getvalue()


def _make_sample_chart_png(width: int = 640, height: int = 360) -> bytes:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Dark teal bars with good contrast + light pastel bar with low contrast
    draw.rectangle([100, 120, 180, 300], fill=(71, 127, 120))
    draw.rectangle([230, 80, 310, 300], fill=(225, 232, 228))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_excel_xlsx_upload_and_analysis_plus_invalid_excel():
    xlsx_bytes = _build_minimal_xlsx_bytes()
    resp = client.post(
        "/api/upload-dataset",
        files={
            "file": (
                "quarterly.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    ds = resp.json()
    assert ds["source"] == "excel"
    assert ds["sheet_name"] == "SalesData"
    assert ds["headers"] == ["Quarter", "Revenue"]
    assert ds["row_count"] == 2
    assert ds["preview_rows"] == [["Q1", "50"], ["Q2", "55"]]

    analyze = client.post(
        "/api/analyze",
        json={
            "dataset_id": ds["dataset_id"],
            "settings": {
                "chart_type": "bar",
                "x_column": "Quarter",
                "y_column": "Revenue",
                "y_min": 45,
            },
        },
    )
    assert analyze.status_code == 200
    lf = next(f for f in analyze.json()["findings"] if f["id"] == "lie_factor")
    assert lf["evidence"]["lie_factor"] == pytest.approx(10.0)

    # Corrupted xlsx rejected cleanly
    bad_xlsx = client.post(
        "/api/upload-dataset",
        files={"file": ("broken.xlsx", b"not-a-zip", "application/octet-stream")},
    )
    assert bad_xlsx.status_code == 400


def test_chart_only_image_analysis_and_invalid_image():
    png_bytes = _make_sample_chart_png(640, 360)
    resp = client.post(
        "/api/analyze-image",
        files={"file": ("bar_chart.png", png_bytes, "image/png")},
        data={"ocr_text": "Revenue\n45\n50\n55\nQ1 50\nQ2 55"},
    )
    assert resp.status_code == 200, resp.text
    img_res = resp.json()
    assert img_res["width"] == 640
    assert img_res["height"] == 360
    assert img_res["background_hex"] == "#FFFFFF"
    assert len(img_res["dominant_colors"]) >= 1
    assert len(img_res["checks_run_from_image"]) >= 3
    assert len(img_res["checks_requiring_dataset"]) >= 4
    assert img_res["extracted_rows"] == [["Q1", "50"], ["Q2", "55"]]
    assert any(f["id"] == "image_ocr_nonzero_ticks" for f in img_res["image_findings"])

    bad_img = client.post(
        "/api/analyze-image",
        files={"file": ("bad.png", b"not an image", "image/png")},
    )
    assert bad_img.status_code == 400


def test_ai_status_honest_when_key_missing_and_pdf_export_works(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    ai = client.get("/api/ai-status").json()
    assert ai["configured"] is False
    assert "GEMINI_API_KEY" in ai["required_env_vars"]

    # Upload image + dataset and verify PDF download contains valid PDF binary
    png_bytes = _make_sample_chart_png(640, 360)
    img_id = client.post(
        "/api/analyze-image",
        files={"file": ("bar_chart.png", png_bytes, "image/png")},
    ).json()["image_id"]

    sample = client.post("/api/samples/truncated_sales_misleading.csv").json()
    analysis = client.post(
        "/api/analyze",
        json={
            "dataset_id": sample["dataset_id"],
            "image_id": img_id,
            "settings": {
                "chart_type": "bar",
                "x_column": "Period",
                "y_column": "Revenue_Millions",
                "y_min": 45,
            },
        },
    ).json()

    pdf_resp = client.get(f"/api/report/{analysis['analysis_id']}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 2000
