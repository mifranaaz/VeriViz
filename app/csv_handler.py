from __future__ import annotations

import csv
from datetime import datetime, timedelta
import importlib.util
import io
import math
import re
import zipfile
from dataclasses import dataclass
from typing import Any, Optional
import xml.etree.ElementTree as ET

import pandas as pd

from app.schemas import ColumnProfile, DatasetPreviewResponse

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ROWS = 50_000
PREVIEW_LIMIT = 50

_NUMERIC_RE = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?$")
_PLAIN_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?%?$")
_DATE_HINT_RE = re.compile(
    r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s,-]+\d{2,4}|"
    r"\d{4}[-/]\d{1,2}$)",
    re.IGNORECASE,
)

_EXCEL_BUILTIN_DATE_FMTS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47}


class DatasetValidationError(Exception):
    """Raised when an uploaded CSV, Excel, or table fails structural or type validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class StoredDataset:
    dataset_id: str
    filename: str
    source: str
    headers: list[str]
    rows: list[list[str]]
    columns: list[ColumnProfile]
    warnings: list[str]
    suggested_x: str
    suggested_y: Optional[str]
    suggested_y2: Optional[str]
    suggested_pct: Optional[str]
    sheet_name: Optional[str] = None
    raw_bytes: Optional[bytes] = None


def try_parse_number(raw: str) -> tuple[bool, Optional[float], bool]:
    """Parse a raw string into a finite float, returning (ok, value, had_percent)."""
    text = raw.strip()
    if not text:
        return False, None, False
    had_percent = text.endswith("%")
    cleaned = text[:-1].strip() if had_percent else text

    if not (_NUMERIC_RE.match(text) or _PLAIN_NUM_RE.match(text)):
        return False, None, had_percent

    cleaned_no_commas = cleaned.replace(",", "")
    try:
        val = float(cleaned_no_commas)
    except ValueError:
        return False, None, had_percent

    if not math.isfinite(val):
        return False, None, had_percent
    return True, val, had_percent


def try_parse_date(raw: str) -> Optional[pd.Timestamp]:
    """Attempt to parse a string with explicit date structure (never plain numbers)."""
    text = raw.strip()
    if not text:
        return None
    is_num, _, _ = try_parse_number(text)
    if is_num:
        return None
    if not _DATE_HINT_RE.search(text):
        return None
    try:
        ts = pd.to_datetime(text, errors="raise")
    except Exception:
        return None
    if pd.isna(ts):
        return None
    return ts


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    if not raw_bytes or not raw_bytes.strip():
        raise DatasetValidationError("Uploaded CSV file is empty.", status_code=400)
    if len(raw_bytes) > MAX_FILE_BYTES:
        mb = len(raw_bytes) / (1024 * 1024)
        raise DatasetValidationError(
            f"Uploaded file is too large ({mb:.2f} MB). Maximum allowed size is 5.00 MB.",
            status_code=413,
        )
    if b"\x00" in raw_bytes[:4096]:
        raise DatasetValidationError(
            "File appears to be binary rather than a text CSV file.",
            status_code=400,
        )
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DatasetValidationError(
        "Could not decode CSV file as UTF-8 or Latin-1 text.",
        status_code=400,
    )


def _deduplicate_headers(raw_headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    headers: list[str] = []
    for idx, h in enumerate(raw_headers):
        base = str(h).strip() or f"Column_{idx + 1}"
        if base in seen:
            seen[base] += 1
            headers.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 1
            headers.append(base)
    return headers


def _normalize_tabular_rows(
    parsed_rows: list[list[str]],
    file_label: str = "CSV",
) -> tuple[list[str], list[list[str]]]:
    non_empty_rows = [row for row in parsed_rows if any(str(cell).strip() != "" for cell in row)]
    if not non_empty_rows:
        raise DatasetValidationError(f"Uploaded {file_label} file contains no readable rows.", status_code=400)

    raw_headers = [str(c) for c in non_empty_rows[0]]
    data_rows = non_empty_rows[1:]
    if not raw_headers or all(h.strip() == "" for h in raw_headers):
        raise DatasetValidationError(f"{file_label} header row is empty.", status_code=400)
    if not data_rows:
        raise DatasetValidationError(
            f"{file_label} file contains headers but no data rows.",
            status_code=400,
        )
    if len(data_rows) > MAX_ROWS:
        raise DatasetValidationError(
            f"Dataset has {len(data_rows):,} rows, exceeding the maximum limit of {MAX_ROWS:,} rows.",
            status_code=413,
        )

    headers = _deduplicate_headers(raw_headers)
    width = len(headers)
    normalized_rows: list[list[str]] = []
    for row in data_rows:
        trimmed = [str(cell).strip() if cell is not None else "" for cell in row[:width]]
        if len(trimmed) < width:
            trimmed.extend([""] * (width - len(trimmed)))
        normalized_rows.append(trimmed)

    return headers, normalized_rows


def parse_csv_bytes(raw_bytes: bytes, filename: str = "upload.csv") -> tuple[list[str], list[list[str]]]:
    """Decode and parse CSV bytes into cleaned headers and rectangular string rows."""
    text = _decode_csv_bytes(raw_bytes)
    lines = text.splitlines()
    if not lines:
        raise DatasetValidationError("Uploaded CSV file is empty.", status_code=400)

    sample = "\n".join(lines[:10])
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    parsed_rows = list(reader)
    return _normalize_tabular_rows(parsed_rows, file_label="CSV")


def _col_ref_to_idx(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _excel_serial_to_iso(serial: float) -> str:
    base = datetime(1899, 12, 30)
    dt = base + timedelta(days=serial)
    return dt.strftime("%Y-%m-%d")


def _parse_xlsx_ooxml(raw_bytes: bytes) -> tuple[list[list[str]], str, list[str]]:
    """Zero-dependency OOXML .xlsx parser supporting shared strings, inline strings, dates, and column alignment."""
    warnings: list[str] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise DatasetValidationError("Uploaded Excel file is corrupted or not a valid .xlsx archive.", status_code=400) from exc

    with zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names:
            raise DatasetValidationError("Invalid .xlsx workbook: missing xl/workbook.xml.", status_code=400)

        # Shared strings
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared_strings.append("".join(parts))

        # Styles -> date format indices
        date_xf_indices: set[int] = set()
        if "xl/styles.xml" in names:
            st_root = ET.fromstring(zf.read("xl/styles.xml"))
            custom_date_ids: set[int] = set(_EXCEL_BUILTIN_DATE_FMTS)
            for num_fmt in st_root.iter():
                if num_fmt.tag.endswith("}numFmt"):
                    fmt_id = num_fmt.attrib.get("numFmtId")
                    fmt_code = (num_fmt.attrib.get("formatCode") or "").lower()
                    if fmt_id and any(tok in fmt_code for tok in ("yy", "mm", "dd")) and "h" not in fmt_code:
                        try:
                            custom_date_ids.add(int(fmt_id))
                        except ValueError:
                            pass
            for el in st_root.iter():
                if el.tag.endswith("}cellXfs"):
                    for xf_idx, xf in enumerate(el):
                        try:
                            nid = int(xf.attrib.get("numFmtId", "-1"))
                            if nid in custom_date_ids:
                                date_xf_indices.add(xf_idx)
                        except ValueError:
                            pass

        # Workbook sheets & rels
        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        sheets_info: list[tuple[str, str]] = []
        for el in wb_root.iter():
            if el.tag.endswith("}sheet"):
                sname = el.attrib.get("name", "Sheet1")
                rid = None
                for k, v in el.attrib.items():
                    if k.endswith("}id") or k == "r:id":
                        rid = v
                        break
                if rid:
                    sheets_info.append((sname, rid))

        rel_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rel_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rel_root:
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target", "")
                if rid and target:
                    norm = target.lstrip("/")
                    if not norm.startswith("xl/"):
                        norm = f"xl/{norm}"
                    rel_map[rid] = norm

        if len(sheets_info) > 1:
            warnings.append(
                f"Excel workbook contains {len(sheets_info)} sheets; analyzed the first sheet ('{sheets_info[0][0]}')."
            )

        sheet_name = sheets_info[0][0] if sheets_info else "Sheet1"
        sheet_path = rel_map.get(sheets_info[0][1], "xl/worksheets/sheet1.xml") if sheets_info else "xl/worksheets/sheet1.xml"
        if sheet_path not in names:
            sheet_candidates = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheet_candidates:
                raise DatasetValidationError("No readable worksheet found inside Excel file.", status_code=400)
            sheet_path = sheet_candidates[0]

        ws_root = ET.fromstring(zf.read(sheet_path))
        rows_dict: list[dict[int, str]] = []
        max_col_idx = 0

        for row_el in ws_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_map: dict[int, str] = {}
            fallback_col = 0
            for c_el in row_el:
                if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                    continue
                ref = c_el.attrib.get("r", "")
                col_idx = _col_ref_to_idx(ref) if ref else fallback_col
                fallback_col = col_idx + 1
                max_col_idx = max(max_col_idx, col_idx)

                cell_type = c_el.attrib.get("t", "")
                style_idx = c_el.attrib.get("s")
                val_text = ""

                if cell_type == "inlineStr":
                    parts = [t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    val_text = "".join(parts)
                else:
                    v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                    raw_v = v_el.text if v_el is not None and v_el.text is not None else ""
                    if cell_type == "s" and raw_v != "":
                        try:
                            val_text = shared_strings[int(raw_v)]
                        except (ValueError, IndexError):
                            val_text = raw_v
                    elif cell_type == "b":
                        val_text = "TRUE" if raw_v == "1" else "FALSE"
                    elif style_idx is not None and raw_v != "" and cell_type in ("", "n"):
                        try:
                            if int(style_idx) in date_xf_indices:
                                val_text = _excel_serial_to_iso(float(raw_v))
                            else:
                                fval = float(raw_v)
                                val_text = str(int(fval)) if fval.is_integer() else raw_v
                        except ValueError:
                            val_text = raw_v
                    else:
                        val_text = raw_v

                row_map[col_idx] = val_text.strip()
            if row_map:
                rows_dict.append(row_map)

        width = max_col_idx + 1
        matrix: list[list[str]] = []
        for rmap in rows_dict:
            matrix.append([rmap.get(i, "") for i in range(width)])
        return matrix, sheet_name, warnings


def parse_excel_bytes(
    raw_bytes: bytes,
    filename: str = "upload.xlsx",
) -> tuple[list[str], list[list[str]], str, list[str]]:
    """Parse .xlsx/.xlsm Excel bytes into (headers, rows, sheet_name, warnings)."""
    if not raw_bytes:
        raise DatasetValidationError("Uploaded Excel file is empty.", status_code=400)
    if len(raw_bytes) > MAX_FILE_BYTES:
        mb = len(raw_bytes) / (1024 * 1024)
        raise DatasetValidationError(
            f"Uploaded Excel file is too large ({mb:.2f} MB). Maximum allowed size is 5.00 MB.",
            status_code=413,
        )

    lower = filename.lower()
    if lower.endswith(".xls") and not lower.endswith((".xlsx", ".xlsm")):
        if importlib.util.find_spec("xlrd") is None:
            raise DatasetValidationError(
                "Legacy binary .xls files require 'xlrd' or conversion to .xlsx / .csv. Please save your workbook as .xlsx or .csv and re-upload.",
                status_code=400,
            )

    warnings: list[str] = []
    if importlib.util.find_spec("openpyxl") is not None and lower.endswith((".xlsx", ".xlsm")):
        import openpyxl  # type: ignore

        try:
            wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        except Exception as exc:
            raise DatasetValidationError(f"Could not read Excel workbook: {exc}", status_code=400) from exc
        sheet_names = wb.sheetnames
        if not sheet_names:
            raise DatasetValidationError("Excel workbook contains no sheets.", status_code=400)
        if len(sheet_names) > 1:
            warnings.append(
                f"Excel workbook contains {len(sheet_names)} sheets; analyzed the first sheet ('{sheet_names[0]}')."
            )
        sheet_name = sheet_names[0]
        ws = wb[sheet_name]
        matrix = []
        for row in ws.iter_rows(values_only=True):
            row_strs = []
            for cell in row:
                if cell is None:
                    row_strs.append("")
                elif isinstance(cell, datetime):
                    row_strs.append(cell.strftime("%Y-%m-%d"))
                else:
                    row_strs.append(str(cell).strip())
            matrix.append(row_strs)
            if len(matrix) > MAX_ROWS + 5:
                break
        wb.close()
    else:
        matrix, sheet_name, ooxml_warns = _parse_xlsx_ooxml(raw_bytes)
        warnings.extend(ooxml_warns)

    headers, normalized_rows = _normalize_tabular_rows(matrix, file_label="Excel")
    return headers, normalized_rows, sheet_name, warnings


def parse_tabular_upload(
    raw_bytes: bytes,
    filename: str = "upload.csv",
) -> tuple[list[str], list[list[str]], str, Optional[str], list[str]]:
    """
    Dispatch CSV or Excel uploads cleanly, returning:
    (headers, rows, source_type, sheet_name, warnings).
    """
    lower = (filename or "").lower()
    if lower.endswith((".xlsx", ".xlsm", ".xls")):
        headers, rows, sheet_name, warns = parse_excel_bytes(raw_bytes, filename=filename)
        return headers, rows, "excel", sheet_name, warns
    headers, rows = parse_csv_bytes(raw_bytes, filename=filename)
    return headers, rows, "csv", None, []


def build_stored_dataset(
    dataset_id: str,
    filename: str,
    headers: list[str],
    rows: list[list[str]],
    source: str = "csv",
    sheet_name: Optional[str] = None,
    extra_warnings: Optional[list[str]] = None,
) -> StoredDataset:
    """Profile columns, detect potential data quality warnings, and suggest chart columns."""
    if not headers:
        raise DatasetValidationError("Dataset must contain at least one column.", status_code=400)
    if not rows:
        raise DatasetValidationError("Dataset contains no data rows.", status_code=400)
    if len(rows) > MAX_ROWS:
        raise DatasetValidationError(
            f"Dataset has {len(rows):,} rows, exceeding the maximum limit of {MAX_ROWS:,} rows.",
            status_code=413,
        )

    profiles: list[ColumnProfile] = []
    warnings: list[str] = list(extra_warnings or [])

    for col_idx, name in enumerate(headers):
        col_values = [row[col_idx] if col_idx < len(row) else "" for row in rows]
        non_empty = [v for v in col_values if v.strip() != ""]
        missing_count = len(col_values) - len(non_empty)
        numeric_count = 0
        date_count = 0
        has_percent_suffix = False

        for val in non_empty:
            is_num, _, had_pct = try_parse_number(val)
            if is_num:
                numeric_count += 1
                if had_pct:
                    has_percent_suffix = True
            elif try_parse_date(val) is not None:
                date_count += 1

        if not non_empty:
            inferred = "empty"
        elif numeric_count == len(non_empty):
            inferred = "numeric"
        elif date_count == len(non_empty):
            inferred = "date"
        elif numeric_count == 0 and date_count == 0:
            inferred = "text"
        else:
            inferred = "mixed"

        if missing_count > 0:
            warnings.append(
                f"Column '{name}' has {missing_count} missing value(s)."
            )
        if inferred == "mixed":
            warnings.append(
                f"Column '{name}' mixes numeric/date entries with text ({numeric_count} numeric, {len(non_empty) - numeric_count} non-numeric)."
            )

        profiles.append(
            ColumnProfile(
                name=name,
                inferred_type=inferred,  # type: ignore[arg-type]
                non_empty_count=len(non_empty),
                missing_count=missing_count,
                numeric_count=numeric_count,
                date_count=date_count,
                unique_count=len(set(non_empty)),
                has_percent_suffix=has_percent_suffix,
                sample_values=non_empty[:4],
            )
        )

    if len(headers) < 2:
        warnings.append(
            "Only one column found. Add a second column for X labels and Y values."
        )

    numeric_cols = [p for p in profiles if p.inferred_type == "numeric"]
    non_numeric_cols = [p for p in profiles if p.inferred_type in ("text", "date")]

    suggested_x = non_numeric_cols[0].name if non_numeric_cols else headers[0]

    remaining_numeric = [p.name for p in numeric_cols if p.name != suggested_x]
    if not remaining_numeric and numeric_cols:
        remaining_numeric = [numeric_cols[0].name]

    suggested_y = remaining_numeric[0] if remaining_numeric else (headers[1] if len(headers) > 1 else None)
    suggested_y2 = remaining_numeric[1] if len(remaining_numeric) > 1 else None

    suggested_pct = None
    pct_keywords = ("%", "percent", "pct", "share", "proportion")
    for p in numeric_cols:
        if p.has_percent_suffix or any(kw in p.name.lower() for kw in pct_keywords):
            if p.name != suggested_y:
                suggested_pct = p.name
                break

    return StoredDataset(
        dataset_id=dataset_id,
        filename=filename,
        source=source,
        headers=headers,
        rows=rows,
        columns=profiles,
        warnings=warnings,
        suggested_x=suggested_x,
        suggested_y=suggested_y,
        suggested_y2=suggested_y2,
        suggested_pct=suggested_pct,
        sheet_name=sheet_name,
    )


def dataset_to_preview(ds: StoredDataset) -> DatasetPreviewResponse:
    return DatasetPreviewResponse(
        dataset_id=ds.dataset_id,
        filename=ds.filename,
        source=ds.source,  # type: ignore[arg-type]
        sheet_name=ds.sheet_name,
        headers=ds.headers,
        row_count=len(ds.rows),
        preview_rows=ds.rows[:PREVIEW_LIMIT],
        columns=ds.columns,
        warnings=ds.warnings,
        suggested_x=ds.suggested_x,
        suggested_y=ds.suggested_y,
        suggested_y2=ds.suggested_y2,
        suggested_pct=ds.suggested_pct,
    )


def extract_numeric_series(
    ds: StoredDataset,
    column_name: str,
) -> tuple[list[float], bool]:
    """Validate and parse a full numeric column, raising clear errors on missing values or text."""
    if column_name not in ds.headers:
        raise DatasetValidationError(
            f"Selected numeric column '{column_name}' does not exist in dataset.",
            status_code=400,
        )
    col_idx = ds.headers.index(column_name)
    values: list[float] = []
    missing_rows: list[int] = []
    text_errors: list[str] = []
    any_percent = False

    for row_num, row in enumerate(ds.rows, start=1):
        raw = row[col_idx].strip() if col_idx < len(row) else ""
        if raw == "":
            missing_rows.append(row_num)
            continue
        ok, val, had_pct = try_parse_number(raw)
        if not ok or val is None:
            text_errors.append(f"row {row_num} ('{raw}')")
            continue
        if had_pct:
            any_percent = True
        values.append(val)

    if text_errors:
        preview = ", ".join(text_errors[:5])
        extra = f" (and {len(text_errors) - 5} more)" if len(text_errors) > 5 else ""
        raise DatasetValidationError(
            f"Column '{column_name}' contains non-numeric text at {preview}{extra}. Please choose a numeric column or fix the values.",
            status_code=400,
        )

    if missing_rows:
        preview_rows = ", ".join(str(r) for r in missing_rows[:8])
        extra = f" (and {len(missing_rows) - 8} more)" if len(missing_rows) > 8 else ""
        raise DatasetValidationError(
            f"Column '{column_name}' has {len(missing_rows)} missing value(s) at row(s) {preview_rows}{extra}. Please fill or remove missing values before analysis.",
            status_code=400,
        )

    return values, any_percent


def extract_numeric_series_allowing_missing(
    ds: StoredDataset,
    column_name: str,
) -> dict[str, Any]:
    """
    Parse a numeric column while tracking missing and non-numeric cells without failing.
    Used by Statistical Uncertainty Analyzer and Chart Recommendations.
    """
    if column_name not in ds.headers:
        raise DatasetValidationError(
            f"Selected numeric column '{column_name}' does not exist in dataset.",
            status_code=400,
        )
    col_idx = ds.headers.index(column_name)
    aligned_values: list[Optional[float]] = []
    valid_values: list[float] = []
    valid_row_numbers: list[int] = []
    missing_rows: list[int] = []
    non_numeric_rows: list[int] = []

    for row_num, row in enumerate(ds.rows, start=1):
        raw = row[col_idx].strip() if col_idx < len(row) else ""
        if raw == "":
            missing_rows.append(row_num)
            aligned_values.append(None)
            continue
        ok, val, _ = try_parse_number(raw)
        if not ok or val is None:
            non_numeric_rows.append(row_num)
            aligned_values.append(None)
            continue
        valid_values.append(val)
        valid_row_numbers.append(row_num)
        aligned_values.append(val)

    return {
        "aligned_values": aligned_values,
        "valid_values": valid_values,
        "valid_row_numbers": valid_row_numbers,
        "missing_rows": missing_rows,
        "non_numeric_rows": non_numeric_rows,
    }


def extract_label_series(ds: StoredDataset, column_name: str) -> list[str]:
    """Validate and extract label strings for the X / category column."""
    if column_name not in ds.headers:
        raise DatasetValidationError(
            f"Selected label column '{column_name}' does not exist in dataset.",
            status_code=400,
        )
    col_idx = ds.headers.index(column_name)
    labels: list[str] = []
    missing_rows: list[int] = []
    for row_num, row in enumerate(ds.rows, start=1):
        raw = row[col_idx].strip() if col_idx < len(row) else ""
        if raw == "":
            missing_rows.append(row_num)
        labels.append(raw)

    if missing_rows:
        preview_rows = ", ".join(str(r) for r in missing_rows[:8])
        raise DatasetValidationError(
            f"Label column '{column_name}' has {len(missing_rows)} missing value(s) at row(s) {preview_rows}.",
            status_code=400,
        )
    return labels
