from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator


ChartType = Literal["bar", "line", "pie"]
ExtendedChartType = Literal["bar", "line", "scatter", "histogram", "box", "pie", "donut", "heatmap", "area"]
SeverityType = Literal["HIGH", "WARNING", "INFO"]
SeverityLabel = Literal["High", "Medium", "Low"]
ClaimDirection = Literal["increase", "decrease", "no_change"]
ClaimUnit = Literal["percent", "times"]
ClaimVerdictStatus = Literal["Verified", "Partially supported", "Contradicted", "Insufficient evidence"]


class ColumnProfile(BaseModel):
    name: str
    inferred_type: Literal["numeric", "date", "text", "mixed", "empty"]
    non_empty_count: int
    missing_count: int
    numeric_count: int
    date_count: int
    unique_count: int = 0
    has_percent_suffix: bool = False
    sample_values: list[str] = Field(default_factory=list)


class DatasetPreviewResponse(BaseModel):
    dataset_id: str
    filename: str
    source: Literal["csv", "excel", "ocr_table", "chart_image", "sample"] = "csv"
    sheet_name: Optional[str] = None
    headers: list[str]
    row_count: int
    preview_rows: list[list[str]]
    columns: list[ColumnProfile]
    warnings: list[str] = Field(default_factory=list)
    suggested_x: str
    suggested_y: Optional[str] = None
    suggested_y2: Optional[str] = None
    suggested_pct: Optional[str] = None


class TableDatasetRequest(BaseModel):
    filename: str = "ocr_extracted_data.csv"
    headers: list[str]
    rows: list[list[Any]]
    source: Literal["ocr_table", "csv", "excel"] = "ocr_table"


class ChartSettings(BaseModel):
    chart_type: ChartType = "bar"
    x_column: str
    y_column: str
    y2_column: Optional[str] = None
    declared_pct_column: Optional[str] = None
    values_are_percentages: bool = False
    y_min: Optional[float] = None
    y_max: Optional[float] = None
    inverted_axis: bool = False
    dual_axis: bool = False
    is_3d: bool = False
    first_row: int = 1
    last_row: Optional[int] = None
    compare_item_a: Optional[str] = None
    compare_item_b: Optional[str] = None

    @field_validator("first_row")
    @classmethod
    def validate_first_row(cls, value: int) -> int:
        if value < 1:
            raise ValueError("first_row must be at least 1.")
        return value


class ClaimInput(BaseModel):
    item_a: str
    item_b: str
    direction: ClaimDirection
    magnitude_value: Optional[float] = None
    magnitude_unit: Optional[ClaimUnit] = "percent"
    claims_causation: bool = False


class AnalyzeRequest(BaseModel):
    dataset_id: str
    settings: ChartSettings
    claim: Optional[ClaimInput] = None
    claim_text: Optional[str] = None
    title: Optional[str] = None
    image_id: Optional[str] = None


class ExtractedClaimResult(BaseModel):
    raw_statement: str
    verdict: ClaimVerdictStatus
    item_a: Optional[str] = None
    item_b: Optional[str] = None
    claimed_direction: Optional[ClaimDirection] = None
    claimed_magnitude: Optional[float] = None
    claimed_unit: Optional[ClaimUnit] = None
    claims_causation: bool = False
    actual_val_a: Optional[float] = None
    actual_val_b: Optional[float] = None
    actual_change_pct: Optional[float] = None
    actual_multiplier: Optional[float] = None
    explanation: str
    evidence_summary: str
    sample_size: int = 0
    pearson_r: Optional[float] = None


class HighlightRegion(BaseModel):
    kind: Literal[
        "truncated_axis",
        "lie_factor",
        "pie_slices",
        "uneven_intervals",
        "inverted_axis",
        "dual_axis",
        "effect_3d",
        "chosen_window",
        "claim_points",
        "missing_labels",
        "none",
    ] = "none"
    label: Optional[str] = None
    indices: list[int] = Field(default_factory=list)
    y_min: Optional[float] = None
    y_max: Optional[float] = None
    note: Optional[str] = None


class WhyFlaggedExplanation(BaseModel):
    what_detected: str
    evidence_from_data: str
    mathematical_explanation: str
    why_misleading: str
    how_to_fix: str


class Finding(BaseModel):
    id: str
    check_number: int
    name: str
    severity: SeverityType
    severity_label: SeverityLabel = "Medium"
    confidence_level: SeverityLabel = "High"
    confidence_score: float = 0.95
    detected: bool = True
    evidence: dict[str, Any] = Field(default_factory=dict)
    evidence_text: str
    impact: str
    suggested_fix: str
    limits: str
    why_flagged: Optional[WhyFlaggedExplanation] = None
    highlight: HighlightRegion = Field(default_factory=HighlightRegion)


class ChartRenderPayload(BaseModel):
    chart_type: ChartType
    labels: list[str]
    x_numeric_or_time: Optional[list[float]] = None
    x_origin_iso: Optional[str] = None
    x_scale_type: Literal["category", "linear", "time"] = "category"
    values: list[float]
    y2_values: Optional[list[float]] = None
    y_label: str
    y2_label: Optional[str] = None
    y_min: Optional[float] = None
    y_max: Optional[float] = None
    begin_at_zero: bool = True
    inverted_axis: bool = False
    dual_axis: bool = False
    is_3d: bool = False
    highlight_window_range: Optional[list[int]] = None
    trendline_all: Optional[list[float]] = None
    trendline_window: Optional[list[float]] = None
    annotation_note: Optional[str] = None


class CheckLimitInfo(BaseModel):
    check_number: int
    name: str
    summary: str
    limits: str


# --- Feature 2: Truth Simulator ---
class SimulationRequest(BaseModel):
    dataset_id: str
    settings: ChartSettings
    sim_y_min: Optional[float] = None
    sim_y_max: Optional[float] = None
    sim_step_size: Optional[float] = None
    sim_baseline_zero: bool = False
    sim_aspect_ratio: float = 1.8
    sim_inverted: bool = False
    sim_first_row: Optional[int] = None
    sim_last_row: Optional[int] = None


class SimulationResponse(BaseModel):
    original_chart: ChartRenderPayload
    simulated_chart: ChartRenderPayload
    original_span: float
    simulated_span: float
    original_visual_ratio: Optional[float] = None
    simulated_visual_ratio: Optional[float] = None
    simulated_lie_factor: Optional[float] = None
    lie_factor_note: str
    aspect_ratio: float
    step_size: Optional[float] = None
    sim_first_row: int = 1
    sim_last_row: int = 1
    total_rows: int = 1
    simulated_slope: Optional[float] = None
    full_dataset_slope: Optional[float] = None
    visual_impact_summary: str
    changes_from_original: list[str] = Field(default_factory=list)


# --- Feature 5: Intelligent Chart Recommendation ---
class ChartRecommendationItem(BaseModel):
    id: str
    chart_type: ExtendedChartType
    title: str
    recommended: bool = True
    suitability_score: int
    reason: str
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    secondary_column: Optional[str] = None
    fields_used: list[str] = Field(default_factory=list)
    insight_revealed: str
    why_better_than_current: str = ""
    limitations_to_avoid: str
    chart_spec: dict[str, Any] = Field(default_factory=dict)


class RecommendationsResponse(BaseModel):
    dataset_id: str
    filename: str
    row_count: int
    numeric_columns: list[str] = Field(default_factory=list)
    categorical_columns: list[str] = Field(default_factory=list)
    date_columns: list[str] = Field(default_factory=list)
    recommendations: list[ChartRecommendationItem] = Field(default_factory=list)
    unsuitable_notes: list[str] = Field(default_factory=list)


# --- Feature 7: Statistical Uncertainty Analyzer ---
class OutlierPoint(BaseModel):
    row_number: int
    label: str
    value: float
    method: str
    z_score: Optional[float] = None


class UncertaintyReport(BaseModel):
    column_name: str
    sample_size: int
    total_rows: int
    missing_count: int
    completeness_pct: float
    non_numeric_count: int = 0
    is_time_ordered: bool = False
    sufficient_for_stats: bool = True
    insufficiency_reason: Optional[str] = None
    mean: Optional[float] = None
    median: Optional[float] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    std_dev: Optional[float] = None
    variance: Optional[float] = None
    iqr: Optional[float] = None
    coefficient_of_variation: Optional[float] = None
    skewness: Optional[float] = None
    normality_p_value: Optional[float] = None
    standard_error: Optional[float] = None
    ci_95_lower: Optional[float] = None
    ci_95_upper: Optional[float] = None
    bootstrap_ci_lower: Optional[float] = None
    bootstrap_ci_upper: Optional[float] = None
    margin_of_error: Optional[float] = None
    ci_method_note: str
    outliers: list[OutlierPoint] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    why_error_occurred: str = ""
    recommended_solutions: list[str] = Field(default_factory=list)
    plain_language_meaning: str
    limitations: str
    labels: list[str] = Field(default_factory=list)
    values: list[Optional[float]] = Field(default_factory=list)


# --- Feature 14: Accessibility Audit ---
class AccessibilityIssue(BaseModel):
    id: str
    category: str
    title: str
    severity: SeverityLabel
    description: str
    wcag_criterion: str
    measured_value: Optional[str] = None
    recommended_fix: str


class ColorSwatchAudit(BaseModel):
    hex_color: str
    label: str
    contrast_vs_bg: float
    passes_aa_text: bool
    passes_graphic_3_1: bool


class AccessibilityAuditReport(BaseModel):
    accessibility_score: int
    scoring_method: str
    wcag_level_summary: str
    background_hex: str
    palette_audits: list[ColorSwatchAudit] = Field(default_factory=list)
    issues: list[AccessibilityIssue] = Field(default_factory=list)
    passed_checks: list[str] = Field(default_factory=list)
    suggested_palette: list[str] = Field(default_factory=list)
    suggested_alt_text: str
    plain_language_description: str
    can_auto_improve: bool = True
    improved_chart_spec: Optional[dict[str, Any]] = None


# --- Image Analysis & AI Status ---
class ImageColorInfo(BaseModel):
    hex_color: str
    pixel_share_pct: float
    contrast_vs_bg: float
    passes_aa_text: bool
    passes_graphic_3_1: bool


class ImageAnalysisResult(BaseModel):
    image_id: str
    filename: str
    width: int
    height: int
    aspect_ratio: float
    format: str
    background_hex: str
    dominant_colors: list[ImageColorInfo] = Field(default_factory=list)
    ocr_text: str = ""
    extracted_rows: list[list[str]] = Field(default_factory=list)
    detected_units: list[str] = Field(default_factory=list)
    image_findings: list[Finding] = Field(default_factory=list)
    accessibility_preview: Optional[AccessibilityAuditReport] = None
    checks_run_from_image: list[str] = Field(default_factory=list)
    checks_requiring_dataset: list[str] = Field(default_factory=list)
    image_data_url: str
    limitations: str


class AIStatus(BaseModel):
    configured: bool
    provider: str
    model: Optional[str] = None
    required_env_vars: list[str] = Field(default_factory=list)
    narrative_summary: Optional[str] = None
    note: str


class AnalysisResult(BaseModel):
    analysis_id: str
    dataset_id: str
    image_id: Optional[str] = None
    filename: str
    title: str
    created_at: str
    integrity_score: int
    integrity_scoring_method: str = (
        "Starts at 100; deducts 25 pts per High issue and 12 pts per Medium/Warning issue (floor 10)."
    )
    status: Literal["verified", "warnings", "issues_detected"]
    status_message: str
    total_rows: int
    shown_rows: int
    first_row: int
    last_row: int
    settings: ChartSettings
    claim: Optional[ClaimInput] = None
    claim_text: Optional[str] = None
    extracted_claims: list[ExtractedClaimResult] = Field(default_factory=list)
    findings: list[Finding]
    advisory_notes: list[str] = Field(default_factory=list)
    passed_checks: list[str] = Field(default_factory=list)
    check_limits: list[CheckLimitInfo] = Field(default_factory=list)
    original_chart: ChartRenderPayload
    honest_chart: ChartRenderPayload
    corrections_applied: list[str] = Field(default_factory=list)
    uncertainty: Optional[UncertaintyReport] = None
    accessibility: Optional[AccessibilityAuditReport] = None
    recommendations: Optional[RecommendationsResponse] = None
    image_analysis: Optional[ImageAnalysisResult] = None
    ai_status: Optional[AIStatus] = None
    solved: bool = False


class ExtensionInspectRequest(BaseModel):
    image_data_url: str
    filename: str = "webpage_chart.png"
    page_url: str = ""
    page_title: str = ""
    caption_text: str = ""


class ExtensionInspectResponse(BaseModel):
    image_analysis: ImageAnalysisResult
    workbench_url: str
    page_url: str = ""
    caption_text: str = ""
    ai_status: AIStatus


# --- AI Automatic CSV Correction & File Generation ---
class RepairChangeLogEntry(BaseModel):
    row_id: str
    column_name: str
    original_value: str
    new_value: str
    issue_category: str
    correction_method: str
    reason: str


class RepairReviewItem(BaseModel):
    original_row: int
    column_name: str
    issue_category: str
    flagged_value: str
    review_reason: str
    suggested_action: str
    isolated_from_cleaned: bool = False
    row_snapshot: dict[str, str] = Field(default_factory=dict)


class RepairIssueSummary(BaseModel):
    category: str
    column_name: str
    detected_count: int
    auto_fixed_count: int
    review_required_count: int
    description: str


class RepairValidationMetrics(BaseModel):
    missing_values: int
    duplicate_rows: int
    invalid_data_types: int
    invalid_dates: int
    inconsistent_categories: int
    invalid_percentages: int
    negative_value_flags: int
    extreme_outliers: int
    out_of_range_values: int
    formatting_inconsistencies: int
    reopen_verified: bool = True


class RepairOutputFiles(BaseModel):
    cleaned_csv_filename: str
    cleaned_csv_url: str
    correction_report_filename: str
    correction_report_url: str
    change_log_filename: str
    change_log_url: str
    review_required_filename: Optional[str] = None
    review_required_url: Optional[str] = None


class RepairResult(BaseModel):
    repair_id: str
    original_filename: str
    cleaned_dataset_id: str
    created_at: str
    status_message: str
    original_record_count: int
    corrected_record_count: int
    column_count: int
    headers: list[str]
    issues_detected_count: int
    issues_auto_fixed_count: int
    issues_requiring_review_count: int
    data_quality_before: float
    data_quality_after: float
    quality_scoring_method: str
    validation_before: RepairValidationMetrics
    validation_after: RepairValidationMetrics
    issue_summaries: list[RepairIssueSummary] = Field(default_factory=list)
    change_log: list[RepairChangeLogEntry] = Field(default_factory=list)
    review_items: list[RepairReviewItem] = Field(default_factory=list)
    cleaned_preview_rows: list[list[str]] = Field(default_factory=list)
    cleaned_dataset_preview: DatasetPreviewResponse
    files: RepairOutputFiles
    limitations: list[str] = Field(default_factory=list)


class HistorySummaryItem(BaseModel):
    analysis_id: str
    title: str
    filename: str
    chart_type: ChartType
    created_at: str
    integrity_score: int
    accessibility_score: Optional[int] = None
    status: Literal["verified", "warnings", "issues_detected"]
    high_count: int
    warning_count: int
    total_findings: int
    preview_labels: list[str]
    preview_values: list[float]


class DashboardStats(BaseModel):
    charts_analyzed: int
    verified_charts: int
    detected_issues: int
    high_severity_issues: int
    warning_issues: int
    average_integrity_score: Optional[float] = None
    average_accessibility_score: Optional[float] = None
