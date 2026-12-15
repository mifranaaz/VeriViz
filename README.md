# VeriViz · ChartCheck — Editorial Intelligence Visualization Auditing Platform

**VeriViz · ChartCheck** is an explainable, light-themed (`Editorial Intelligence`) data visualization integrity platform. It audits uploaded charts and datasets across five integrated intelligence modules, exposes exact mathematical evidence, lets users simulate presentation choices, checks statistical uncertainty, audits WCAG accessibility, recommends appropriate visualizations, and exports multi-page PDF / HTML / JSON audit reports.

## Tech Stack

- **Backend:** Python 3.12+, FastAPI, pandas, NumPy, SciPy, Pillow, pytest (no database, no login, no mandatory paid keys)
- **Frontend:** Plain HTML5, CSS3 (`#F7F8F5` / `#FFFFFF` / `#477F78` / `#273B39`), Vanilla ES Modules, Chart.js v4, Tesseract.js v5, Lucide Icons
- **Optional AI Synthesis:** `google-genai` when `GEMINI_API_KEY` is configured on the backend (all core checks run deterministically in Python even without credentials)

## Quick Setup & Run

1. **Install dependencies:**
   ```bash
   python -m pip install -r requirements.txt
   ```

2. **Optional Gemini integration (backend only):**
   ```bash
   set GEMINI_API_KEY=your_key_here
   ```
   *(Optional model override: `VERIVIZ_GEMINI_MODEL`, default `gemini-2.5-flash`.)*

3. **Start the FastAPI server:**
   ```bash
   python -m uvicorn main:app --reload --port 8000
   ```

4. **Open in browser:**
   Visit `http://127.0.0.1:8000`

5. **Run all tests:**
   ```bash
   python -m pytest -v tests/
   ```

## Integrated Auditing Modules

1. **Explainable AI Misleadingness Detection** (`app/checks/`, `app/explainability.py`):
   - Checks 1–7: Truncated Y-axis (bar High / line Warning), Lie Factor (`((b-a)/(a-m)) / ((b-a)/a)`), Pie math (`99%–101%`, slice `value/total` parity, negatives), Uneven numeric/date intervals, Inverted/Dual/3D settings, Chosen Window OLS linear regression comparison, and Claim verification (`percent`/`times`, causation warning, Pearson `r`, `n < 10`), plus missing/generic labels.
   - Assigns `Low` / `Medium` / `High` severity, confidence levels, interactive chart region highlighting, and expandable **"Why was this flagged?"** breakdowns.
2. **Truth Simulator (Interactive What-If Analysis)** (`app/simulator.py`, `static/js/simulator.js`):
   - Interactively adjusts Y-min, Y-max, tick interval step size, scale range padding, bar baseline, aspect ratio, and axis inversion side-by-side without changing underlying numbers.
3. **Intelligent Chart Recommendations** (`app/recommendations.py`, `static/js/recommendations.js`):
   - Inspects column schemas and types to recommend and generate live **Bar, Line, Area, Scatter, Histogram, Box Plot, Heatmap**, and **Pie/Donut** (only when appropriate) charts.
4. **Statistical Uncertainty Analyzer** (`app/uncertainty.py`, `static/js/uncertainty.js`):
   - Computes sample size, completeness, SD, IQR, CV, Standard Error, Student-$t$ 95% CI + Bootstrap CI, Margin of Error, and IQR/Z-score outliers; withholds CIs honestly when `n < 5` and warns on time-ordering, skewness, or `n < 10`.
5. **WCAG Accessibility Audit** (`app/accessibility.py`, `static/js/accessibility.js`):
   - Measures real WCAG 2.1 luminance contrast ratios (`>= 4.5:1` text, `>= 3.0:1` graphics), color-only reliance, typography size, missing titles/units/legends, generates alt text & plain-language descriptions, and provides one-click **"Apply Accessibility Improvements"** before-and-after previews.
6. **Unified Upload & Export** (`app/csv_handler.py`, `app/image_analyzer.py`, `app/report_pdf.py`):
   - Supports **CSV**, **Excel (`.xlsx`/`.xlsm`)**, **Chart-Only Image inspection** (Pillow + Tesseract.js OCR + editable table), and **PDF / HTML / JSON** report downloads.
7. **AI Automatic CSV Correction & File Generation** (`app/csv_repair.py`, `app/repair_storage.py`, `app/repair_pdf.py`, `static/js/repair.js`):
   - **Upload -> Detect -> Auto-Repair -> Re-Validate -> Download -> Analyze**: Automatically fixes safe formatting (`$1,200.50` -> `1200.5`), standardizes inconsistent categories (`north`/`  NORTH  ` -> `North`), normalizes mixed dates to ISO `YYYY-MM-DD`, removes exact duplicates, applies bounded numeric imputation, and isolates corrupted/ambiguous records (`error_text`, invalid dates `2025-02-30`, outliers, negatives, invalid percentages) for review without fabricating data.
   - Generates real downloadable deliverables (`veriviz_cleaned_dataset.csv`, `veriviz_correction_report.pdf`, `veriviz_change_log.csv`, and conditional `veriviz_review_required.csv`) via path-traversal-guarded temporary job storage and immediately activates the cleaned CSV across all 6 auditing tabs with no second upload required.
   - Sample faulty CSV included at [`sample_data/veriviz_error_test_dataset.csv`](sample_data/veriviz_error_test_dataset.csv).
