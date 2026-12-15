from __future__ import annotations

from typing import Any, Optional

import numpy as np
from scipy import stats

from app.csv_handler import DatasetValidationError
from app.schemas import ChartSettings, ClaimInput, Finding, HighlightRegion

CLAIM_CHECK_LIMITS = (
    "Verifies claimed direction and change size (% or times) directly against dataset values, "
    "computes Pearson r where numeric/time scales apply, warns when sample size n < 10, and "
    "flags causal claims because observational chart data cannot prove causation alone."
)


def _compute_applicable_correlation(
    settings: ChartSettings,
    values_all: list[float],
    y2_all: Optional[list[float]],
    x_diag_all: dict,
) -> tuple[Optional[float], Optional[float], str]:
    """Compute Pearson correlation r and p-value when comparing two continuous variables."""
    n = len(values_all)
    if n < 3:
        return None, None, "Correlation requires at least 3 data points."

    if y2_all is not None:
        if np.std(values_all) < 1e-12 or np.std(y2_all) < 1e-12:
            return None, None, f"Correlation between '{settings.y_column}' and '{settings.y2_column}' is undefined (zero variance)."
        r, p = stats.pearsonr(values_all, y2_all)
        return float(r), float(p), f"Pearson correlation ({settings.y_column} vs {settings.y2_column})"

    if x_diag_all.get("coords") and not x_diag_all.get("non_monotonic"):
        coords = [float(c) for c in x_diag_all["coords"]]
        if np.std(coords) < 1e-12 or np.std(values_all) < 1e-12:
            return None, None, f"Correlation between '{settings.x_column}' and '{settings.y_column}' is undefined (zero variance)."
        r, p = stats.pearsonr(coords, values_all)
        return float(r), float(p), f"Pearson trend correlation ({settings.x_column} vs {settings.y_column})"

    return None, None, "Correlation does not apply to unordered categorical X labels."


def check_claim(
    settings: ChartSettings,
    claim: Optional[ClaimInput],
    labels_all: list[str],
    values_all: list[float],
    y2_all: Optional[list[float]],
    x_diag_all: dict,
    first_row: int,
    last_row: int,
) -> tuple[list[Finding], Optional[str]]:
    """
    Check 7: Verify claim direction, magnitude (% or times), causation disclaimer,
    applicable correlation, and sample size (< 10 warning).
    """
    if claim is None:
        return [], "Check 7 (Claim Verification): No claim submitted."

    if claim.item_a not in labels_all:
        raise DatasetValidationError(
            f"Claim baseline item '{claim.item_a}' was not found in column '{settings.x_column}'.",
            status_code=400,
        )
    if claim.item_b not in labels_all:
        raise DatasetValidationError(
            f"Claim comparison item '{claim.item_b}' was not found in column '{settings.x_column}'.",
            status_code=400,
        )
    if claim.item_a == claim.item_b:
        raise DatasetValidationError(
            "Claim item A and item B must be two different items or periods.",
            status_code=400,
        )

    idx_a = labels_all.index(claim.item_a)
    idx_b = labels_all.index(claim.item_b)
    val_a = values_all[idx_a]
    val_b = values_all[idx_b]
    diff = val_b - val_a

    # Map indices to shown window for interactive highlight if inside shown window
    shown_highlight_indices = [
        idx - (first_row - 1)
        for idx in (idx_a, idx_b)
        if (first_row - 1) <= idx < last_row
    ]

    sample_size = len(values_all)
    r_val, p_val, corr_desc = _compute_applicable_correlation(
        settings, values_all, y2_all, x_diag_all
    )
    corr_clause = (
        f"; {corr_desc}: r = {r_val:.3f} (p = {p_val:.4f}, n = {sample_size})"
        if r_val is not None and p_val is not None
        else f"; sample size n = {sample_size} ({corr_desc})"
    )

    findings: list[Finding] = []
    actual_dir = "increase" if diff > 1e-9 else ("decrease" if diff < -1e-9 else "no_change")

    base_ev: dict[str, Any] = {
        "item_a": claim.item_a,
        "item_b": claim.item_b,
        "val_a": val_a,
        "val_b": val_b,
        "actual_difference": round(diff, 6),
        "actual_direction": actual_dir,
        "claimed_direction": claim.direction,
        "sample_size": sample_size,
        "pearson_r": round(r_val, 4) if r_val is not None else None,
        "p_value": round(p_val, 4) if p_val is not None else None,
        "correlation_context": corr_desc,
    }

    # 1. Direction check
    if claim.direction != actual_dir:
        findings.append(
            Finding(
                id="claim_direction_mismatch",
                check_number=7,
                name="Claimed Direction Contradicts Data",
                severity="HIGH",
                evidence=dict(base_ev),
                evidence_text=(
                    f"Claim asserts '{claim.direction}' from '{claim.item_a}' ({val_a:g}) to "
                    f"'{claim.item_b}' ({val_b:g}), but actual change is {diff:+g} ({actual_dir}){corr_clause}."
                ),
                impact="The headline conclusion states the opposite directional movement from the underlying numbers.",
                suggested_fix=f"Update the claim to reflect the actual {actual_dir} from {val_a:g} to {val_b:g}.",
                limits=CLAIM_CHECK_LIMITS,
                highlight=HighlightRegion(
                    kind="claim_points",
                    indices=shown_highlight_indices,
                    note=f"Claimed {claim.direction}, actual {actual_dir} ({val_a:g} → {val_b:g})",
                ),
            )
        )

    # 2. Magnitude check (% or times)
    if claim.magnitude_value is not None:
        claimed_mag = float(claim.magnitude_value)
        unit = claim.magnitude_unit or "percent"

        if unit == "percent":
            if abs(val_a) < 1e-12:
                findings.append(
                    Finding(
                        id="claim_size_uncomputable",
                        check_number=7,
                        name="Percentage Claim Cannot Be Computed From Zero",
                        severity="WARNING",
                        evidence=dict(base_ev, claimed_percent=claimed_mag),
                        evidence_text=(
                            f"Claim specifies {claimed_mag:g}% change, but baseline '{claim.item_a}' is 0 "
                            f"(percentage change from zero is undefined){corr_clause}."
                        ),
                        impact="Percentage claims starting from a zero baseline produce infinite or undefined ratios.",
                        suggested_fix=f"State the absolute change ({diff:+g}) rather than a percentage.",
                        limits=CLAIM_CHECK_LIMITS,
                        highlight=HighlightRegion(kind="claim_points", indices=shown_highlight_indices),
                    )
                )
            else:
                actual_signed_pct = ((val_b - val_a) / abs(val_a)) * 100.0
                if claim.direction == "increase":
                    expected_signed_pct = abs(claimed_mag)
                elif claim.direction == "decrease":
                    expected_signed_pct = -abs(claimed_mag)
                else:
                    expected_signed_pct = 0.0

                diff_pp = abs(actual_signed_pct - expected_signed_pct)
                tol_pp = max(2.0, 0.10 * max(abs(actual_signed_pct), abs(expected_signed_pct)))
                if diff_pp > tol_pp:
                    findings.append(
                        Finding(
                            id="claim_size_mismatch",
                            check_number=7,
                            name="Claimed Percentage Magnitude Inaccurate",
                            severity="HIGH",
                            evidence=dict(
                                base_ev,
                                claimed_percent=expected_signed_pct,
                                actual_percent=round(actual_signed_pct, 2),
                                discrepancy_pp=round(diff_pp, 2),
                            ),
                            evidence_text=(
                                f"Claim states {expected_signed_pct:+.1f}% from '{claim.item_a}' ({val_a:g}) "
                                f"to '{claim.item_b}' ({val_b:g}), whereas actual change is {actual_signed_pct:+.2f}% "
                                f"(off by {diff_pp:.2f} percentage points){corr_clause}."
                            ),
                            impact="Readers are given an exaggerated or understated magnitude of change compared with the raw data.",
                            suggested_fix=f"Revise the stated figure to {actual_signed_pct:+.1f}% ({val_a:g} → {val_b:g}).",
                            limits=CLAIM_CHECK_LIMITS,
                            highlight=HighlightRegion(
                                kind="claim_points",
                                indices=shown_highlight_indices,
                                note=f"Claimed {expected_signed_pct:+.1f}%, actual {actual_signed_pct:+.1f}%",
                            ),
                        )
                    )
        elif unit == "times":
            if val_a <= 0 or val_b <= 0:
                findings.append(
                    Finding(
                        id="claim_size_uncomputable",
                        check_number=7,
                        name="Multiplier Claim Undefined Across Non-Positive Values",
                        severity="WARNING",
                        evidence=dict(base_ev, claimed_times=claimed_mag),
                        evidence_text=(
                            f"Claim uses a '{claimed_mag:g} times' multiplier, which is undefined for "
                            f"non-positive values ({val_a:g} → {val_b:g}){corr_clause}."
                        ),
                        impact="Multiplicative ratios break down across zero or negative observations.",
                        suggested_fix=f"Report the absolute difference ({diff:+g}) instead of a multiplier.",
                        limits=CLAIM_CHECK_LIMITS,
                        highlight=HighlightRegion(kind="claim_points", indices=shown_highlight_indices),
                    )
                )
            else:
                ratio_b_over_a = val_b / val_a
                ratio_a_over_b = val_a / val_b
                if claim.direction == "decrease" and abs(claimed_mag) >= 1.0:
                    actual_factor = ratio_a_over_b
                    expected_factor = abs(claimed_mag)
                    factor_desc = f"{actual_factor:.2f}x decrease (ratio {ratio_b_over_a:.2f}x)"
                else:
                    actual_factor = ratio_b_over_a
                    expected_factor = 1.0 if claim.direction == "no_change" else abs(claimed_mag)
                    factor_desc = f"{actual_factor:.2f}x"

                diff_factor = abs(actual_factor - expected_factor)
                tol_factor = max(0.10, 0.10 * max(actual_factor, expected_factor))
                if diff_factor > tol_factor:
                    findings.append(
                        Finding(
                            id="claim_size_mismatch",
                            check_number=7,
                            name="Claimed Multiplier ('Times') Inaccurate",
                            severity="HIGH",
                            evidence=dict(
                                base_ev,
                                claimed_times=expected_factor,
                                actual_times=round(actual_factor, 3),
                                ratio_b_over_a=round(ratio_b_over_a, 3),
                            ),
                            evidence_text=(
                                f"Claim asserts {expected_factor:g} times ({claim.direction}) between '{claim.item_a}' "
                                f"({val_a:g}) and '{claim.item_b}' ({val_b:g}), while actual multiplier is "
                                f"{factor_desc}{corr_clause}."
                            ),
                            impact="Stating an inflated or incorrect multiple misleads readers about relative scale.",
                            suggested_fix=f"Replace '{expected_factor:g} times' with the verified factor of {actual_factor:.2f}x.",
                            limits=CLAIM_CHECK_LIMITS,
                            highlight=HighlightRegion(
                                kind="claim_points",
                                indices=shown_highlight_indices,
                                note=f"Claimed {expected_factor:g}x, actual {actual_factor:.2f}x",
                            ),
                        )
                    )

    # 3. Causation check
    if claim.claims_causation:
        findings.append(
            Finding(
                id="claim_causation_unsupported",
                check_number=7,
                name="Causal Claim Unsupported by Chart Data",
                severity="HIGH",
                evidence=dict(base_ev, claims_causation=True),
                evidence_text=(
                    f"Causal claim connecting '{claim.item_a}' and '{claim.item_b}' is not supported by this data alone"
                    f"{corr_clause}."
                ),
                impact=(
                    "A cause-and-effect claim is not supported by this data alone: observational summaries "
                    "cannot rule out confounding variables, reverse causality, or coincidence."
                ),
                suggested_fix="Reframe as an observed association or difference, and cite controlled experiments for causality.",
                limits=CLAIM_CHECK_LIMITS,
                highlight=HighlightRegion(
                    kind="claim_points",
                    indices=shown_highlight_indices,
                    note="Causation is not supported by this data alone",
                ),
            )
        )

    # 4. Small sample size (< 10 points) warning
    if sample_size < 10:
        findings.append(
            Finding(
                id="claim_small_sample",
                check_number=7,
                name="Small Sample Size (Fewer Than 10 Points)",
                severity="WARNING",
                evidence=dict(base_ev, threshold=10),
                evidence_text=(
                    f"Dataset contains only n = {sample_size} points (fewer than 10 points){corr_clause}."
                ),
                impact=(
                    "Conclusions drawn from fewer than 10 data points are highly sensitive to single-point noise "
                    "and lack statistical reliability."
                ),
                suggested_fix="Collect additional observations (n >= 10) or qualify findings as preliminary.",
                limits=CLAIM_CHECK_LIMITS,
                highlight=HighlightRegion(kind="claim_points", indices=shown_highlight_indices),
            )
        )

    if findings:
        return findings, None

    return [], (
        f"Check 7 (Claim Verification): Passed — '{claim.item_a}' ({val_a:g}) to '{claim.item_b}' ({val_b:g}) "
        f"matches '{claim.direction}'{corr_clause}."
    )
