from __future__ import annotations

import base64
import csv
import io
from pathlib import Path
import uuid

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.accessibility import audit_chart_accessibility
from app.ai_service import get_ai_status
from app.checks.interval_checks import analyze_x_axis_scale
from app.checks.runner import resolve_window_bounds, run_analysis, solve_and_correct_analysis
from app.claim_extractor import extract_and_verify_claims
from app.csv_handler import (
    DatasetValidationError,
    StoredDataset,
    build_stored_dataset,
    dataset_to_preview,
    extract_label_series,
    extract_numeric_series,
    parse_csv_bytes,
    parse_tabular_upload,
)
from app.csv_repair import repair_csv_bytes
from app.image_analyzer import analyze_chart_image_bytes
from app.recommendations import generate_chart_recommendations
from app.repair_storage import repair_storage
from app.report_builder import build_html_report
from app.report_pdf import build_pdf_report
from app.schemas import (
    AIStatus,
    AccessibilityAuditReport,
    AnalysisResult,
    AnalyzeRequest,
    ChartSettings,
    DashboardStats,
    DatasetPreviewResponse,
    ExtensionInspectRequest,
    ExtensionInspectResponse,
    ExtractedClaimResult,
    HistorySummaryItem,
    ImageAnalysisResult,
    RecommendationsResponse,
    RepairResult,
    SimulationRequest,
    SimulationResponse,
    TableDatasetRequest,
    UncertaintyReport,
)
from app.simulator import run_truth_simulation
from app.state import StoredImage, store
from app.uncertainty import analyze_statistical_uncertainty

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SAMPLE_DATA_DIR = BASE_DIR / "sample_data"

SAMPLE_CATALOG = [
    {
        "id": "truncated_sales_misleading.csv",
        "name": "Q1–Q4 Revenue (Truncated Axis & Lie Factor 10x)",
        "description": "Values 50 to 55 with y_min = 45 — demonstrates HIGH severity truncated bar axis and Lie Factor = 10.",
        "preset_settings": {
            "chart_type": "bar",
            "y_min": 45,
            "y_max": 56,
            "inverted_axis": False,
            "dual_axis": False,
            "is_3d": False,
            "first_row": 1,
            "last_row": 4,
        },
        "preset_claim": {
            "item_a": "Q1 2025",
            "item_b": "Q4 2025",
            "direction": "increase",
            "magnitude_value": 100,
            "magnitude_unit": "percent",
            "claims_causation": True,
        },
    },
    {
        "id": "pie_over_100_misleading.csv",
        "name": "Market Share Pie (Totals 130%)",
        "description": "Pie slices 60%, 45%, 25% — flagged as exceeding the 99%–101% pie total constraint.",
        "preset_settings": {
            "chart_type": "pie",
            "values_are_percentages": True,
            "is_3d": True,
            "first_row": 1,
            "last_row": 3,
        },
        "preset_claim": None,
    },
    {
        "id": "cherry_picked_growth.csv",
        "name": "Active Users (Cherry-Picked Window)",
        "description": "Overall 12-month decline, while rows 4–8 show a sharp misleading upward climb.",
        "preset_settings": {
            "chart_type": "line",
            "y_min": 65,
            "first_row": 4,
            "last_row": 8,
        },
        "preset_claim": {
            "item_a": "2025-04-01",
            "item_b": "2025-08-01",
            "direction": "increase",
            "magnitude_value": 41.7,
            "magnitude_unit": "percent",
            "claims_causation": True,
        },
    },
    {
        "id": "uneven_timeline_misleading.csv",
        "name": "Adoption Timeline (Uneven Date Intervals)",
        "description": "Dates spanning 2014, 2015, 2019, and 2025 plotted at equal horizontal spacing.",
        "preset_settings": {
            "chart_type": "line",
            "y_min": 0,
            "first_row": 1,
            "last_row": 4,
        },
        "preset_claim": None,
    },
    {
        "id": "honest_revenue_quarterly.csv",
        "name": "Monthly Revenue 2025 (Honest Baseline)",
        "description": "Clean 12-month progression starting at y_min = 0 with even monthly spacing.",
        "preset_settings": {
            "chart_type": "bar",
            "y_min": 0,
            "first_row": 1,
            "last_row": 12,
        },
        "preset_claim": None,
    },
    {
        "id": "honest_market_share_pie.csv",
        "name": "Product Mix Pie (Honest 100%)",
        "description": "Raw units and matching declared shares (45%, 35%, 20%) summing cleanly to 100%.",
        "preset_settings": {
            "chart_type": "pie",
            "x_column": "Category",
            "y_column": "Units_Sold",
            "declared_pct_column": "Declared_Share",
            "first_row": 1,
            "last_row": 3,
        },
        "preset_claim": None,
    },
]

app = FastAPI(
    title="VeriViz ChartCheck API",
    description="Misleading Data Visualization Detector — Editorial Intelligence",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(chrome-extension://.*|moz-extension://.*|http://(localhost|127\.0\.0\.1)(:\d+)?)$",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DatasetValidationError)
async def dataset_validation_exception_handler(_, exc: DatasetValidationError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": "VeriViz ChartCheck"}


@app.get("/api/ai-status", response_model=AIStatus)
async def ai_status() -> AIStatus:
    return get_ai_status()


@app.get("/api/samples")
async def list_samples() -> list[dict]:
    available = []
    for item in SAMPLE_CATALOG:
        path = SAMPLE_DATA_DIR / item["id"]
        if path.is_file():
            available.append(item)
    return available


@app.post("/api/samples/{sample_id}", response_model=DatasetPreviewResponse)
async def load_sample(sample_id: str) -> DatasetPreviewResponse:
    match = next((s for s in SAMPLE_CATALOG if s["id"] == sample_id), None)
    if match is None:
        raise HTTPException(status_code=404, detail=f"Sample dataset '{sample_id}' not found.")
    path = SAMPLE_DATA_DIR / sample_id
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Sample CSV file '{sample_id}' is missing.")
    raw_bytes = path.read_bytes()
    headers, rows = parse_csv_bytes(raw_bytes, filename=sample_id)
    dataset_id = uuid.uuid4().hex[:12]
    ds = build_stored_dataset(
        dataset_id=dataset_id,
        filename=sample_id,
        headers=headers,
        rows=rows,
        source="sample",
    )
    ds.raw_bytes = raw_bytes
    store.save_dataset(ds)
    return dataset_to_preview(ds)


@app.post("/api/upload-csv", response_model=DatasetPreviewResponse)
async def upload_csv(file: UploadFile = File(...)) -> DatasetPreviewResponse:
    filename = file.filename or "upload.csv"
    raw_bytes = await file.read()
    headers, rows, source_type, sheet_name, extra_warns = parse_tabular_upload(raw_bytes, filename=filename)
    dataset_id = uuid.uuid4().hex[:12]
    ds = build_stored_dataset(
        dataset_id=dataset_id,
        filename=filename,
        headers=headers,
        rows=rows,
        source=source_type,
        sheet_name=sheet_name,
        extra_warnings=extra_warns,
    )
    ds.raw_bytes = raw_bytes
    store.save_dataset(ds)
    return dataset_to_preview(ds)


@app.post("/api/upload-dataset", response_model=DatasetPreviewResponse)
async def upload_dataset(file: UploadFile = File(...)) -> DatasetPreviewResponse:
    """Unified CSV / Excel (.xlsx/.xlsm) dataset upload endpoint."""
    return await upload_csv(file)


@app.post("/api/analyze-image", response_model=ImageAnalysisResult)
async def analyze_image(
    file: UploadFile = File(...),
    ocr_text: str = Form(default=""),
) -> ImageAnalysisResult:
    """Inspect an uploaded chart image (resolution, aspect ratio, WCAG contrast, OCR cues)."""
    filename = file.filename or "chart.png"
    raw_bytes = await file.read()
    img_result, png_bytes = analyze_chart_image_bytes(
        raw_bytes=raw_bytes,
        filename=filename,
        ocr_text=ocr_text,
    )
    store.save_image(
        StoredImage(
            image_id=img_result.image_id,
            filename=filename,
            raw_bytes=png_bytes,
            analysis=img_result,
        )
    )
    return img_result


@app.post("/api/dataset-from-table", response_model=DatasetPreviewResponse)
async def dataset_from_table(payload: TableDatasetRequest) -> DatasetPreviewResponse:
    clean_headers = [str(h).strip() or f"Column_{i + 1}" for i, h in enumerate(payload.headers)]
    clean_rows = [
        [str(cell).strip() if cell is not None else "" for cell in row[: len(clean_headers)]]
        + [""] * max(0, len(clean_headers) - len(row))
        for row in payload.rows
        if any(str(cell).strip() != "" for cell in row)
    ]
    dataset_id = uuid.uuid4().hex[:12]
    ds = build_stored_dataset(
        dataset_id=dataset_id,
        filename=payload.filename or "ocr_extracted_data.csv",
        headers=clean_headers,
        rows=clean_rows,
        source=payload.source,
    )
    store.save_dataset(ds)
    return dataset_to_preview(ds)


@app.get("/api/datasets/{dataset_id}", response_model=DatasetPreviewResponse)
async def get_dataset(dataset_id: str) -> DatasetPreviewResponse:
    ds = store.get_dataset(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset session not found. Please re-upload your CSV.")
    return dataset_to_preview(ds)


@app.post("/api/analyze", response_model=AnalysisResult)
async def analyze_chart(payload: AnalyzeRequest) -> AnalysisResult:
    ds = store.get_dataset(payload.dataset_id)
    if ds is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found in current session. Please upload your CSV, Excel, or table again.",
        )
    stored_img = store.get_image(payload.image_id) if payload.image_id else None
    result = run_analysis(
        dataset=ds,
        settings=payload.settings,
        claim=payload.claim,
        claim_text=payload.claim_text,
        title=payload.title,
        image_analysis=stored_img.analysis if stored_img else None,
    )
    store.save_analysis(result)
    return result


@app.post("/api/verify-claim-text/{dataset_id}", response_model=list[ExtractedClaimResult])
async def verify_claim_text_endpoint(
    dataset_id: str,
    claim_text: str = Form(...),
    x_column: str | None = Form(default=None),
    y_column: str | None = Form(default=None),
    first_row: int = Form(default=1),
    last_row: int | None = Form(default=None),
) -> list[ExtractedClaimResult]:
    """Feature 3: Extract natural-language claims from title/caption text and verify against source data."""
    ds = store.get_dataset(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found in current session.")
    x_col = x_column or ds.suggested_x
    y_col = y_column or ds.suggested_y
    if not y_col:
        raise HTTPException(status_code=400, detail="No numeric Y column available for claim verification.")
    settings = ChartSettings(x_column=x_col, y_column=y_col, first_row=first_row, last_row=last_row)
    labels_all = extract_label_series(ds, x_col)
    values_all, _ = extract_numeric_series(ds, y_col)
    f_row, l_row = resolve_window_bounds(settings, len(values_all))
    x_diag = analyze_x_axis_scale(labels_all)
    return extract_and_verify_claims(
        text=claim_text,
        structured_claim=None,
        settings=settings,
        labels_all=labels_all,
        values_all=values_all,
        y2_all=None,
        x_diag_all=x_diag,
        first_row=f_row,
        last_row=l_row,
    )


@app.post("/api/solve/{analysis_id}", response_model=AnalysisResult)
async def solve_analysis_endpoint(analysis_id: str) -> AnalysisResult:
    """Apply honest corrections, uncertainty annotations, and WCAG improvements, updating the report."""
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    solved = solve_and_correct_analysis(item)
    store.save_analysis(solved)
    return solved


@app.get("/api/images/{image_id}", response_model=ImageAnalysisResult)
async def get_stored_image_analysis(image_id: str) -> ImageAnalysisResult:
    """Retrieve a chart image inspection submitted directly or from the Browser Chart Auditor."""
    stored = store.get_image(image_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Image analysis not found in current session.")
    return stored.analysis


@app.post("/api/extension/inspect", response_model=ExtensionInspectResponse)
async def extension_inspect_chart(payload: ExtensionInspectRequest) -> ExtensionInspectResponse:
    """Feature 11: Browser Chart Auditor extension endpoint accepting captured webpage charts."""
    raw_b64 = payload.image_data_url
    if "," in raw_b64 and raw_b64.startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise DatasetValidationError("Invalid base64 image payload from browser extension.", status_code=400) from exc

    combined_text = "\n".join(p for p in (payload.page_title, payload.caption_text) if p).strip()
    img_result, png_bytes = analyze_chart_image_bytes(
        raw_bytes=img_bytes,
        filename=payload.filename or "webpage_chart.png",
        ocr_text=combined_text,
    )
    store.save_image(
        StoredImage(
            image_id=img_result.image_id,
            filename=img_result.filename,
            raw_bytes=png_bytes,
            analysis=img_result,
        )
    )
    return ExtensionInspectResponse(
        image_analysis=img_result,
        workbench_url=f"/?image_id={img_result.image_id}",
        page_url=payload.page_url,
        caption_text=payload.caption_text,
        ai_status=get_ai_status(),
    )


@app.post("/api/simulate", response_model=SimulationResponse)
async def simulate_chart(payload: SimulationRequest) -> SimulationResponse:
    """Truth Simulator: interactive what-if axis & presentation analysis."""
    ds = store.get_dataset(payload.dataset_id)
    if ds is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found in current session. Please upload your CSV or Excel file again.",
        )
    return run_truth_simulation(ds, payload)


@app.post("/api/recommend/{dataset_id}", response_model=RecommendationsResponse)
async def recommend_visualizations(dataset_id: str) -> RecommendationsResponse:
    """Feature 5: Intelligent Chart Recommendations derived from dataset columns and types."""
    ds = store.get_dataset(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found in current session.")
    return generate_chart_recommendations(ds)


@app.post("/api/uncertainty/{dataset_id}", response_model=UncertaintyReport)
async def uncertainty_analysis(
    dataset_id: str,
    y_column: str,
    x_column: str | None = None,
) -> UncertaintyReport:
    """Feature 7: Statistical Uncertainty Analyzer (handles missing values honestly)."""
    ds = store.get_dataset(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found in current session.")
    return analyze_statistical_uncertainty(ds, column_name=y_column, x_column=x_column)


@app.post("/api/accessibility/improve/{analysis_id}", response_model=AccessibilityAuditReport)
async def apply_accessibility_improvements(analysis_id: str) -> AccessibilityAuditReport:
    """Feature 14: Apply safe automated WCAG contrast, font, label, and alt-text improvements."""
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")

    base_acc = item.accessibility or audit_chart_accessibility(
        settings=item.settings,
        chart_payload=item.honest_chart,
        user_title=item.title,
    )
    spec = base_acc.improved_chart_spec or {}
    improved_chart = item.honest_chart.model_copy(
        update={"y_label": spec.get("y_label", item.honest_chart.y_label)}
    )
    after_report = audit_chart_accessibility(
        settings=item.settings,
        chart_payload=improved_chart,
        user_title=spec.get("title", item.title),
        has_alt_text=True,
        tick_color=spec.get("tick_color", "#273B39"),
        font_size_px=int(spec.get("font_size_px", 13)),
        direct_labels=True,
        legend_visible=True,
        palette_override=spec.get("palette"),
    )
    return after_report


@app.get("/api/stats", response_model=DashboardStats)
async def get_stats() -> DashboardStats:
    return store.get_stats()


@app.get("/api/history", response_model=list[HistorySummaryItem])
async def get_history() -> list[HistorySummaryItem]:
    return store.list_history()


@app.get("/api/history/{analysis_id}", response_model=AnalysisResult)
async def get_history_item(analysis_id: str) -> AnalysisResult:
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return item


@app.delete("/api/history/{analysis_id}")
async def delete_history_item(analysis_id: str) -> dict[str, bool]:
    deleted = store.delete_analysis(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return {"deleted": True}


@app.get("/api/report/{analysis_id}/html")
async def download_html_report(analysis_id: str) -> Response:
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    html_content = build_html_report(item)
    return Response(
        content=html_content,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="chartcheck_report_{analysis_id}.html"'
        },
    )


@app.get("/api/report/{analysis_id}/json")
async def download_json_report(analysis_id: str) -> Response:
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return Response(
        content=item.model_dump_json(indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="chartcheck_report_{analysis_id}.json"'
        },
    )


@app.get("/api/report/{analysis_id}/pdf")
async def download_pdf_report(analysis_id: str) -> Response:
    item = store.get_analysis(analysis_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    img_bytes = None
    if item.image_id:
        stored_img = store.get_image(item.image_id)
        if stored_img is not None:
            img_bytes = stored_img.raw_bytes
    pdf_bytes = build_pdf_report(item, uploaded_image_bytes=img_bytes)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="veriviz_audit_report_{analysis_id}.pdf"'
        },
    )


def _dataset_to_csv_bytes(ds: StoredDataset) -> bytes:
    if ds.raw_bytes is not None and not ds.sheet_name:
        return ds.raw_bytes
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(ds.headers)
    writer.writerows(ds.rows)
    return buf.getvalue().encode("utf-8")


@app.post("/api/repair-csv", response_model=RepairResult)
async def repair_csv_endpoint(file: UploadFile = File(...)) -> RepairResult:
    """Detect errors, safely auto-correct CSV data, generate files, validate, and activate cleaned dataset."""
    filename = Path(file.filename or "upload.csv").name or "upload.csv"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".tsv", ".xlsx", ".xlsm"}:
        raise DatasetValidationError(
            f"Unsupported file format '{suffix or 'none'}'. Please upload a .csv file.",
            status_code=400,
        )
    raw_bytes = await file.read()
    try:
        repair_result, cleaned_ds = repair_csv_bytes(raw_bytes, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.save_dataset(cleaned_ds)
    store.save_repair(repair_result)
    return repair_result


@app.post("/api/repair-dataset/{dataset_id}", response_model=RepairResult)
async def repair_stored_dataset_endpoint(dataset_id: str) -> RepairResult:
    """Run AI Automatic CSV Correction directly on an already uploaded session dataset."""
    ds = store.get_dataset(dataset_id)
    if ds is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found in current session. Please upload your CSV file again.",
        )
    csv_bytes = _dataset_to_csv_bytes(ds)
    safe_name = Path(ds.filename or "dataset.csv").with_suffix(".csv").name
    try:
        repair_result, cleaned_ds = repair_csv_bytes(csv_bytes, filename=safe_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.save_dataset(cleaned_ds)
    store.save_repair(repair_result)
    return repair_result


REPAIR_SAMPLE_ALLOWLIST = {"veriviz_error_test_dataset.csv"}


@app.post("/api/repair-sample/{sample_id}", response_model=RepairResult)
async def repair_sample_dataset(sample_id: str) -> RepairResult:
    """Load and automatically repair the built-in faulty CSV test dataset."""
    if sample_id not in REPAIR_SAMPLE_ALLOWLIST:
        raise HTTPException(status_code=404, detail="Repair test sample not found.")
    path = (SAMPLE_DATA_DIR / sample_id).resolve()
    if not path.is_relative_to(SAMPLE_DATA_DIR.resolve()) or not path.is_file():
        raise HTTPException(status_code=404, detail="Sample file is missing.")
    raw_bytes = path.read_bytes()
    repair_result, cleaned_ds = repair_csv_bytes(raw_bytes, filename=sample_id)
    store.save_dataset(cleaned_ds)
    store.save_repair(repair_result)
    return repair_result


@app.get("/api/repair/{repair_id}", response_model=RepairResult)
async def get_repair_job(repair_id: str) -> RepairResult:
    item = store.get_repair(repair_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Repair job not found in current session.")
    return item


@app.get("/api/repair/{repair_id}/download/{file_key}")
async def download_repair_output(repair_id: str, file_key: str) -> Response:
    """Download generated repair deliverables via allowlisted keys without exposing filesystem paths."""
    try:
        file_path, public_filename, media_type = repair_storage.resolve_download_file(repair_id, file_key)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="Unsupported output file key requested.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid repair job identifier.") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Access denied.") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Requested repair output file was not found.") from exc

    return Response(
        content=file_path.read_bytes(),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{public_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_path))
