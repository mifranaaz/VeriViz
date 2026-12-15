from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import tempfile
from typing import Optional

_REPAIR_ID_RE = re.compile(r"^[a-f0-9]{12}$")

ALLOWED_FILE_KEYS: dict[str, tuple[str, str]] = {
    "cleaned_csv": ("veriviz_cleaned_dataset.csv", "text/csv; charset=utf-8"),
    "correction_report_pdf": ("veriviz_correction_report.pdf", "application/pdf"),
    "change_log_csv": ("veriviz_change_log.csv", "text/csv; charset=utf-8"),
    "review_required_csv": ("veriviz_review_required.csv", "text/csv; charset=utf-8"),
}

_TEMP_BASE_DIR = Path(tempfile.gettempdir()) / "veriviz_repair_jobs"


@dataclass
class RepairFileBundle:
    repair_id: str
    job_dir: Path
    original_path: Path
    files: dict[str, Path]


class RepairStorageManager:
    """Secure temporary file storage for CSV repair jobs with strict path-traversal guards."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = (base_dir or _TEMP_BASE_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._bundles: dict[str, RepairFileBundle] = {}

    def _validate_repair_id(self, repair_id: str) -> str:
        if not _REPAIR_ID_RE.match(repair_id or ""):
            raise ValueError("Invalid repair identifier.")
        return repair_id

    def create_job_dir(self, repair_id: str) -> Path:
        rid = self._validate_repair_id(repair_id)
        job_dir = (self.base_dir / rid).resolve()
        if not job_dir.is_relative_to(self.base_dir):
            raise ValueError("Unsafe job directory path.")
        job_dir.mkdir(parents=True, exist_ok=True)
        return job_dir

    def save_job_files(
        self,
        repair_id: str,
        original_filename: str,
        original_bytes: bytes,
        cleaned_csv_bytes: bytes,
        change_log_bytes: bytes,
        correction_report_pdf_bytes: bytes,
        review_required_bytes: Optional[bytes] = None,
    ) -> RepairFileBundle:
        job_dir = self.create_job_dir(repair_id)
        safe_orig_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(original_filename or "upload.csv").name)[:80]
        orig_path = (job_dir / f"original_{repair_id}_{safe_orig_name}").resolve()
        if not orig_path.is_relative_to(job_dir):
            raise ValueError("Unsafe original file path.")
        orig_path.write_bytes(original_bytes)

        files: dict[str, Path] = {}

        cleaned_path = (job_dir / f"veriviz_cleaned_dataset_{repair_id}.csv").resolve()
        cleaned_path.write_bytes(cleaned_csv_bytes)
        files["cleaned_csv"] = cleaned_path

        log_path = (job_dir / f"veriviz_change_log_{repair_id}.csv").resolve()
        log_path.write_bytes(change_log_bytes)
        files["change_log_csv"] = log_path

        pdf_path = (job_dir / f"veriviz_correction_report_{repair_id}.pdf").resolve()
        pdf_path.write_bytes(correction_report_pdf_bytes)
        files["correction_report_pdf"] = pdf_path

        if review_required_bytes is not None:
            rev_path = (job_dir / f"veriviz_review_required_{repair_id}.csv").resolve()
            rev_path.write_bytes(review_required_bytes)
            files["review_required_csv"] = rev_path

        bundle = RepairFileBundle(
            repair_id=repair_id,
            job_dir=job_dir,
            original_path=orig_path,
            files=files,
        )
        self._bundles[repair_id] = bundle
        return bundle

    def resolve_download_file(self, repair_id: str, file_key: str) -> tuple[Path, str, str]:
        """Validate repair_id and allowlisted file_key; return (path, public_filename, media_type)."""
        rid = self._validate_repair_id(repair_id)
        if file_key not in ALLOWED_FILE_KEYS:
            raise KeyError(f"Unsupported download file key '{file_key}'.")

        bundle = self._bundles.get(rid)
        if bundle is None:
            raise FileNotFoundError("Repair job not found.")

        target_path = bundle.files.get(file_key)
        if target_path is None or not target_path.is_file():
            raise FileNotFoundError("Requested output file does not exist for this repair job.")

        resolved = target_path.resolve()
        if not resolved.is_relative_to(bundle.job_dir.resolve()):
            raise PermissionError("Path traversal check failed.")

        public_filename, media_type = ALLOWED_FILE_KEYS[file_key]
        return resolved, public_filename, media_type


repair_storage = RepairStorageManager()
