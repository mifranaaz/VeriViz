from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from app.csv_handler import StoredDataset
from app.schemas import (
    AnalysisResult,
    DashboardStats,
    HistorySummaryItem,
    ImageAnalysisResult,
    RepairResult,
)


@dataclass
class StoredImage:
    image_id: str
    filename: str
    raw_bytes: bytes
    analysis: ImageAnalysisResult


class InMemoryStore:
    """In-memory session storage for uploaded datasets, images, and completed analyses (no DB)."""

    def __init__(self, max_items: int = 100) -> None:
        self.max_items = max_items
        self.datasets: OrderedDict[str, StoredDataset] = OrderedDict()
        self.analyses: OrderedDict[str, AnalysisResult] = OrderedDict()
        self.images: OrderedDict[str, StoredImage] = OrderedDict()
        self.repairs: OrderedDict[str, RepairResult] = OrderedDict()

    def reset(self) -> None:
        self.datasets.clear()
        self.analyses.clear()
        self.images.clear()
        self.repairs.clear()

    def save_dataset(self, ds: StoredDataset) -> None:
        self.datasets[ds.dataset_id] = ds
        self.datasets.move_to_end(ds.dataset_id)
        while len(self.datasets) > self.max_items:
            self.datasets.popitem(last=False)

    def get_dataset(self, dataset_id: str) -> Optional[StoredDataset]:
        return self.datasets.get(dataset_id)

    def save_image(self, img: StoredImage) -> None:
        self.images[img.image_id] = img
        self.images.move_to_end(img.image_id)
        while len(self.images) > self.max_items:
            self.images.popitem(last=False)

    def get_image(self, image_id: str) -> Optional[StoredImage]:
        return self.images.get(image_id)

    def save_repair(self, result: RepairResult) -> None:
        self.repairs[result.repair_id] = result
        self.repairs.move_to_end(result.repair_id)
        while len(self.repairs) > self.max_items:
            self.repairs.popitem(last=False)

    def get_repair(self, repair_id: str) -> Optional[RepairResult]:
        return self.repairs.get(repair_id)

    def save_analysis(self, result: AnalysisResult) -> None:
        self.analyses[result.analysis_id] = result
        self.analyses.move_to_end(result.analysis_id)
        while len(self.analyses) > self.max_items:
            self.analyses.popitem(last=False)

    def get_analysis(self, analysis_id: str) -> Optional[AnalysisResult]:
        return self.analyses.get(analysis_id)

    def delete_analysis(self, analysis_id: str) -> bool:
        if analysis_id in self.analyses:
            del self.analyses[analysis_id]
            return True
        return False

    def list_history(self) -> list[HistorySummaryItem]:
        items: list[HistorySummaryItem] = []
        for analysis in reversed(list(self.analyses.values())):
            high_count = sum(1 for f in analysis.findings if f.severity == "HIGH")
            warning_count = sum(1 for f in analysis.findings if f.severity == "WARNING")
            acc_score = analysis.accessibility.accessibility_score if analysis.accessibility else None
            items.append(
                HistorySummaryItem(
                    analysis_id=analysis.analysis_id,
                    title=analysis.title,
                    filename=analysis.filename,
                    chart_type=analysis.settings.chart_type,
                    created_at=analysis.created_at,
                    integrity_score=analysis.integrity_score,
                    accessibility_score=acc_score,
                    status=analysis.status,
                    high_count=high_count,
                    warning_count=warning_count,
                    total_findings=len(analysis.findings),
                    preview_labels=analysis.original_chart.labels[:8],
                    preview_values=analysis.original_chart.values[:8],
                )
            )
        return items

    def get_stats(self) -> DashboardStats:
        records = list(self.analyses.values())
        charts_analyzed = len(records)
        verified_charts = sum(1 for r in records if r.status == "verified")
        high_issues = sum(
            1 for r in records for f in r.findings if f.severity == "HIGH"
        )
        warning_issues = sum(
            1 for r in records for f in r.findings if f.severity == "WARNING"
        )
        detected_issues = high_issues + warning_issues
        avg_score = (
            round(sum(r.integrity_score for r in records) / charts_analyzed, 1)
            if charts_analyzed > 0
            else None
        )
        acc_scores = [
            r.accessibility.accessibility_score
            for r in records
            if r.accessibility is not None
        ]
        avg_acc = round(sum(acc_scores) / len(acc_scores), 1) if acc_scores else None
        return DashboardStats(
            charts_analyzed=charts_analyzed,
            verified_charts=verified_charts,
            detected_issues=detected_issues,
            high_severity_issues=high_issues,
            warning_issues=warning_issues,
            average_integrity_score=avg_score,
            average_accessibility_score=avg_acc,
        )


store = InMemoryStore()
