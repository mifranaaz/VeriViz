from __future__ import annotations

import math
from typing import Optional

import numpy as np
from scipy import stats

from app.csv_handler import (
    StoredDataset,
    extract_numeric_series_allowing_missing,
    try_parse_date,
    try_parse_number,
)
from app.schemas import OutlierPoint, UncertaintyReport


def _detect_time_ordered(dataset: StoredDataset, x_column: Optional[str]) -> bool:
    if not x_column or x_column not in dataset.headers:
        return False
    col_idx = dataset.headers.index(x_column)
    vals = [row[col_idx].strip() for row in dataset.rows if col_idx < len(row) and row[col_idx].strip()]
    if len(vals) < 3:
        return False
    if all(try_parse_date(v) is not None for v in vals):
        return True
    parsed_nums = [try_parse_number(v) for v in vals]
    if all(ok and not pct and num is not None and num.is_integer() and 1800 <= num <= 2100 for ok, num, pct in parsed_nums):
        return True
    return False


def analyze_statistical_uncertainty(
    dataset: StoredDataset,
    column_name: str,
    x_column: Optional[str] = None,
) -> UncertaintyReport:
    """
    Analyze sample size, completeness, spread (SD, IQR, CV), standard error,
    95% confidence intervals (t-distribution + bootstrap check), and outliers.
    Withholds CI/MoE honestly when sample size or variance makes estimation invalid.
    """
    ext = extract_numeric_series_allowing_missing(dataset, column_name)
    valid = ext["valid_values"]
    valid_rows = ext["valid_row_numbers"]
    missing_rows = ext["missing_rows"]
    non_num_rows = ext["non_numeric_rows"]
    total_rows = len(dataset.rows)
    n = len(valid)
    missing_count = len(missing_rows)
    completeness_pct = round((n / total_rows) * 100.0, 2) if total_rows > 0 else 0.0

    # Extract labels for chart + outlier identification
    x_idx = dataset.headers.index(x_column) if (x_column and x_column in dataset.headers) else 0
    labels_all = [
        (row[x_idx].strip() if x_idx < len(row) and row[x_idx].strip() else f"Row {i}")
        for i, row in enumerate(dataset.rows, start=1)
    ]
    is_time_ordered = _detect_time_ordered(dataset, x_column)

    warnings: list[str] = []
    if missing_count > 0:
        warnings.append(
            f"{missing_count} missing value(s) detected ({100.0 - completeness_pct:.1f}% incomplete). "
            f"Missing observations may introduce selection bias."
        )
    if non_num_rows:
        warnings.append(
            f"{len(non_num_rows)} non-numeric entry/entries excluded from statistical calculations (rows {non_num_rows[:5]})."
        )

    limitations = (
        "Parametric Standard Error and Student-t 95% confidence intervals assume independent, identically "
        "distributed observations from a broader population. For complete census totals or time-ordered rows, "
        "CIs describe hypothetical process variation rather than random sampling error."
    )

    if n < 2:
        reason = f"Only {n} valid numeric observation(s) in '{column_name}'; at least 2 are required to measure variability."
        warnings.append(reason)
        return UncertaintyReport(
            column_name=column_name,
            sample_size=n,
            total_rows=total_rows,
            missing_count=missing_count,
            completeness_pct=completeness_pct,
            non_numeric_count=len(non_num_rows),
            is_time_ordered=is_time_ordered,
            sufficient_for_stats=False,
            insufficiency_reason=reason,
            ci_method_note="Withheld: sample size < 2.",
            warnings=warnings,
            why_error_occurred="Single or zero valid numeric points lack degrees of freedom (n - 1 <= 0) to estimate variance or confidence bounds.",
            recommended_solutions=[
                "Collect additional numeric observations (ideally n >= 10) before drawing comparative conclusions.",
                "Display raw observation counts (n) directly rather than summary bars or confidence intervals.",
            ],
            plain_language_meaning=(
                f"There are too few numeric observations (n = {n}) to summarize variability, confidence intervals, "
                f"or outliers reliably."
            ),
            limitations=limitations,
            labels=labels_all,
            values=ext["aligned_values"],
        )

    arr = np.asarray(valid, dtype=float)
    mean_v = float(np.mean(arr))
    median_v = float(np.median(arr))
    min_v = float(np.min(arr))
    max_v = float(np.max(arr))
    var_v = float(np.var(arr, ddof=1))
    sd_v = float(np.std(arr, ddof=1))
    q1, q3 = np.percentile(arr, [25, 75])
    iqr_v = float(q3 - q1)
    cv_v = round((sd_v / abs(mean_v)) * 100.0, 2) if abs(mean_v) > 1e-12 else None
    se_v = float(sd_v / math.sqrt(n))

    skew_v: Optional[float] = None
    norm_p: Optional[float] = None
    if n >= 3 and sd_v > 0:
        skew_v = round(float(stats.skew(arr, bias=False)), 3)
        if n <= 5000:
            _, p_sw = stats.shapiro(arr)
            norm_p = round(float(p_sw), 4)

    # Confidence Interval & Margin of Error
    ci_lo: Optional[float] = None
    ci_hi: Optional[float] = None
    boot_lo: Optional[float] = None
    boot_hi: Optional[float] = None
    moe_v: Optional[float] = None

    if n < 5:
        ci_note = (
            f"95% confidence interval withheld: n = {n} (< 5) is too small for dependable t-interval or bootstrap estimation."
        )
        warnings.append(ci_note)
    elif sd_v == 0:
        ci_lo = mean_v
        ci_hi = mean_v
        moe_v = 0.0
        ci_note = "Zero observed variance (all valid observations are identical); MoE = 0."
    else:
        t_crit = float(stats.t.ppf(0.975, df=n - 1))
        moe_v = t_crit * se_v
        ci_lo = mean_v - moe_v
        ci_hi = mean_v + moe_v
        ci_note = f"Student-t 95% CI (df = {n - 1}, t* = {t_crit:.3f}) paired with 1,000-resample bootstrap check."

        # Deterministic bootstrap percentile 95% CI
        rng = np.random.default_rng(42)
        boot_means = np.mean(rng.choice(arr, size=(1000, n), replace=True), axis=1)
        boot_lo = float(np.percentile(boot_means, 2.5))
        boot_hi = float(np.percentile(boot_means, 97.5))

    if n < 10:
        warnings.append(
            f"Small sample size (n = {n} < 10): individual values strongly shift the mean and intervals are wide."
        )
    if is_time_ordered:
        warnings.append(
            "Data appears time-ordered: consecutive periods are often autocorrelated, so naive i.i.d. standard errors can understate true uncertainty."
        )
    if norm_p is not None and norm_p < 0.05 and n < 30:
        warnings.append(
            f"Distribution departs from normality (Shapiro-Wilk p = {norm_p:.4f} with n = {n} < 30). Prefer median ({median_v:g}), IQR ({iqr_v:g}), and bootstrap CI."
        )
    elif skew_v is not None and abs(skew_v) > 1.5:
        warnings.append(
            f"Strong skewness detected (skew = {skew_v:.2f}): the mean ({mean_v:g}) may be pulled by extreme values relative to the median ({median_v:g})."
        )

    # Outliers (IQR fences + Z-score)
    outliers: list[OutlierPoint] = []
    seen_rows: set[int] = set()
    if n >= 4 and iqr_v > 0:
        lo_fence = float(q1 - 1.5 * iqr_v)
        hi_fence = float(q3 + 1.5 * iqr_v)
        for row_num, val in zip(valid_rows, valid):
            if val < lo_fence or val > hi_fence:
                z = (val - mean_v) / sd_v if sd_v > 0 else None
                outliers.append(
                    OutlierPoint(
                        row_number=row_num,
                        label=labels_all[row_num - 1],
                        value=val,
                        method="IQR (1.5×IQR fence)",
                        z_score=round(z, 2) if z is not None else None,
                    )
                )
                seen_rows.add(row_num)
    if n >= 5 and sd_v > 0:
        for row_num, val in zip(valid_rows, valid):
            if row_num in seen_rows:
                continue
            z = (val - mean_v) / sd_v
            if abs(z) > 2.5:
                outliers.append(
                    OutlierPoint(
                        row_number=row_num,
                        label=labels_all[row_num - 1],
                        value=val,
                        method="Z-score (|z| > 2.5)",
                        z_score=round(z, 2),
                    )
                )

    # Plain-language explanation
    parts = [
        f"Across {n} valid observations in '{column_name}', values range from {min_v:g} to {max_v:g} around an average of {mean_v:.3g} (median {median_v:.3g}, SD = {sd_v:.3g})."
    ]
    if ci_lo is not None and ci_hi is not None and moe_v is not None:
        parts.append(
            f"If these rows represent an independent random sample, we are 95% confident the true population mean lies between {ci_lo:.3g} and {ci_hi:.3g} (±{moe_v:.3g})."
        )
    else:
        parts.append(
            "Because fewer than 5 observations are available, a formal confidence interval would give false precision and is withheld."
        )
    if outliers:
        parts.append(
            f"{len(outliers)} outlier observation(s) stand out from the rest of the distribution and can noticeably skew averages or trend slopes."
        )
    if cv_v is not None and cv_v > 50:
        parts.append(
            f"Relative variability is high (CV = {cv_v:.1f}%), meaning small visual differences between bars or points may lie well inside normal noise."
        )

    why_err_parts = [
        "Standard bar/line charts plot raw point values without error bars, sample size (n), or dispersion metrics, causing readers to treat point estimates as exact."
    ]
    if missing_count > 0:
        why_err_parts.append(f"{missing_count} missing value(s) silently shrink the effective sample.")
    if n < 10:
        why_err_parts.append(f"Small sample size (n = {n} < 10) inflates sampling error and t-distribution multipliers.")
    if outliers:
        why_err_parts.append(f"{len(outliers)} extreme outlier(s) pull the sample mean away from typical values.")

    solutions = [
        f"Annotate sample size (n = {n}) and completeness ({completeness_pct:.1f}%) directly in the chart subtitle.",
    ]
    if ci_lo is not None and ci_hi is not None and moe_v is not None:
        solutions.append(f"Overlay 95% confidence bounds ([{ci_lo:.3g}, {ci_hi:.3g}], MoE ±{moe_v:.3g}) on summary views.")
    else:
        solutions.append("Withhold population CIs when n < 5 and collect additional observations before generalizing.")
    if outliers or (skew_v is not None and abs(skew_v) > 1.2):
        solutions.append(f"Report median ({median_v:g}) and IQR ({iqr_v:g}) alongside or instead of the mean due to outliers/skew.")
    if missing_count > 0:
        solutions.append(f"Document or impute the {missing_count} missing row(s) explicitly so sample attrition is transparent.")

    return UncertaintyReport(
        column_name=column_name,
        sample_size=n,
        total_rows=total_rows,
        missing_count=missing_count,
        completeness_pct=completeness_pct,
        non_numeric_count=len(non_num_rows),
        is_time_ordered=is_time_ordered,
        sufficient_for_stats=True,
        mean=round(mean_v, 4),
        median=round(median_v, 4),
        min_value=round(min_v, 4),
        max_value=round(max_v, 4),
        std_dev=round(sd_v, 4),
        variance=round(var_v, 4),
        iqr=round(iqr_v, 4),
        coefficient_of_variation=cv_v,
        skewness=skew_v,
        normality_p_value=norm_p,
        standard_error=round(se_v, 4),
        ci_95_lower=round(ci_lo, 4) if ci_lo is not None else None,
        ci_95_upper=round(ci_hi, 4) if ci_hi is not None else None,
        bootstrap_ci_lower=round(boot_lo, 4) if boot_lo is not None else None,
        bootstrap_ci_upper=round(boot_hi, 4) if boot_hi is not None else None,
        margin_of_error=round(moe_v, 4) if moe_v is not None else None,
        ci_method_note=ci_note,
        outliers=outliers,
        warnings=warnings,
        why_error_occurred=" ".join(why_err_parts),
        recommended_solutions=solutions,
        plain_language_meaning=" ".join(parts),
        limitations=limitations,
        labels=labels_all,
        values=ext["aligned_values"],
    )
