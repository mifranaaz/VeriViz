from __future__ import annotations

import re
from typing import Optional

from app.checks.claim_checks import _compute_applicable_correlation
from app.schemas import ChartSettings, ClaimDirection, ClaimInput, ClaimUnit, ClaimVerdictStatus, ExtractedClaimResult

_SENTENCE_SPLIT_RE = re.compile(r"[.!?\n;]+")

_UP_WORDS_RE = re.compile(
    r"\b(increas(?:e|ed|es|ing)?|grew|grow(?:s|th)?|rose|ris(?:e|en|ing)|jump(?:ed|s)?|surg(?:e|ed|es)?|"
    r"climb(?:ed|s)?|doubl(?:e|ed|es)|tripl(?:e|ed|es)|higher|up|gain(?:ed|s)?)\b",
    re.IGNORECASE,
)
_DOWN_WORDS_RE = re.compile(
    r"\b(decreas(?:e|ed|es|ing)?|fell|fall(?:s|ing)?|drop(?:ped|s)?|declin(?:e|ed|es|ing)?|"
    r"shr(?:ank|ink)|reduc(?:e|ed|es)|lower|down|loss(?:es)?|halv(?:e|ed|es)|cut)\b",
    re.IGNORECASE,
)
_FLAT_WORDS_RE = re.compile(
    r"\b(unchanged|flat|stagnant|remained\s+the\s+same|no\s+change|constant|steady)\b",
    re.IGNORECASE,
)
_CAUSAL_RE = re.compile(
    r"\b(caus(?:e|ed|es|ing)|because\s+of|due\s+to|driven\s+by|drove|led\s+to|result(?:ed)?\s+in|proves?\s+that|thanks\s+to)\b",
    re.IGNORECASE,
)

_PCT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(?:%|percent|pct\b)", re.IGNORECASE)
_TIMES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:x\b|times\b|fold\b)", re.IGNORECASE)
_FROM_TO_RE = re.compile(
    r"\b(?:from|between)\s+([A-Za-z0-9_.\-/ ]{1,32}?)\s+(?:to|and|vs\.?|versus)\s+([A-Za-z0-9_.\-/ ]{1,32}?)(?=$|\s+(?:by|because|due|as|which|with|,|\.))",
    re.IGNORECASE,
)


def _match_label_in_text(fragment: str, labels_all: list[str]) -> Optional[str]:
    frag_low = fragment.strip().lower()
    if not frag_low:
        return None
    for lbl in labels_all:
        if lbl.lower() == frag_low:
            return lbl
    for lbl in labels_all:
        if lbl.lower() in frag_low or frag_low in lbl.lower():
            return lbl
    return None


def _find_mentioned_labels(sentence: str, labels_all: list[str]) -> tuple[Optional[str], Optional[str]]:
    m = _FROM_TO_RE.search(sentence)
    if m:
        la = _match_label_in_text(m.group(1), labels_all)
        lb = _match_label_in_text(m.group(2), labels_all)
        if la and lb and la != lb:
            return la, lb

    # Fallback: scan for exact label occurrences ordered by position in sentence
    sent_low = sentence.lower()
    hits: list[tuple[int, str]] = []
    for lbl in labels_all:
        pos = sent_low.find(lbl.lower())
        if pos >= 0:
            hits.append((pos, lbl))
    hits.sort(key=lambda t: t[0])
    unique_hits: list[str] = []
    for _, lbl in hits:
        if lbl not in unique_hits:
            unique_hits.append(lbl)
    if len(unique_hits) >= 2:
        return unique_hits[0], unique_hits[1]
    return None, None


def _parse_single_statement(
    sentence: str,
    labels_all: list[str],
    labels_shown: list[str],
) -> Optional[dict]:
    has_up = bool(_UP_WORDS_RE.search(sentence))
    has_down = bool(_DOWN_WORDS_RE.search(sentence))
    has_flat = bool(_FLAT_WORDS_RE.search(sentence))
    has_causal = bool(_CAUSAL_RE.search(sentence))
    pct_m = _PCT_RE.search(sentence)
    times_m = _TIMES_RE.search(sentence)

    if not (has_up or has_down or has_flat or pct_m or times_m or has_causal):
        return None

    direction: Optional[ClaimDirection] = None
    if has_up and not has_down:
        direction = "increase"
    elif has_down and not has_up:
        direction = "decrease"
    elif has_flat:
        direction = "no_change"

    mag: Optional[float] = None
    unit: Optional[ClaimUnit] = None
    if pct_m:
        mag = abs(float(pct_m.group(1)))
        unit = "percent"
    elif times_m:
        mag = abs(float(times_m.group(1)))
        unit = "times"
    elif re.search(r"\bdoubl(?:e|ed|es)\b", sentence, re.IGNORECASE):
        direction = direction or "increase"
        mag = 2.0
        unit = "times"
    elif re.search(r"\btripl(?:e|ed|es)\b", sentence, re.IGNORECASE):
        direction = direction or "increase"
        mag = 3.0
        unit = "times"
    elif re.search(r"\bhalv(?:e|ed|es)\b", sentence, re.IGNORECASE):
        direction = direction or "decrease"
        mag = 2.0
        unit = "times"

    item_a, item_b = _find_mentioned_labels(sentence, labels_all)
    if not item_a or not item_b:
        if len(labels_shown) >= 2:
            item_a, item_b = labels_shown[0], labels_shown[-1]
        elif len(labels_all) >= 2:
            item_a, item_b = labels_all[0], labels_all[-1]

    return {
        "raw": sentence.strip(),
        "item_a": item_a,
        "item_b": item_b,
        "direction": direction,
        "magnitude": mag,
        "unit": unit,
        "claims_causation": has_causal,
    }


def classify_claim_against_data(
    raw_statement: str,
    item_a: Optional[str],
    item_b: Optional[str],
    claimed_direction: Optional[ClaimDirection],
    claimed_magnitude: Optional[float],
    claimed_unit: Optional[ClaimUnit],
    claims_causation: bool,
    settings: ChartSettings,
    labels_all: list[str],
    values_all: list[float],
    y2_all: Optional[list[float]],
    x_diag_all: dict,
    first_row: int,
    last_row: int,
) -> ExtractedClaimResult:
    """Recalculate claim against source dataset and classify into 4 verdicts."""
    n = len(values_all)
    r_val, p_val, corr_desc = _compute_applicable_correlation(settings, values_all, y2_all, x_diag_all)
    r_round = round(r_val, 4) if r_val is not None else None

    if not item_a or not item_b or item_a not in labels_all or item_b not in labels_all or item_a == item_b:
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Insufficient evidence",
            item_a=item_a,
            item_b=item_b,
            claimed_direction=claimed_direction,
            claimed_magnitude=claimed_magnitude,
            claimed_unit=claimed_unit,
            claims_causation=claims_causation,
            explanation="Could not map two distinct comparison items/periods from the statement to dataset labels.",
            evidence_summary=f"Available labels start with {labels_all[:4]} (n = {n}).",
            sample_size=n,
            pearson_r=r_round,
        )

    idx_a = labels_all.index(item_a)
    idx_b = labels_all.index(item_b)
    val_a = values_all[idx_a]
    val_b = values_all[idx_b]
    diff = val_b - val_a
    actual_dir: ClaimDirection = "increase" if diff > 1e-9 else ("decrease" if diff < -1e-9 else "no_change")
    actual_pct = ((val_b - val_a) / abs(val_a)) * 100.0 if abs(val_a) > 1e-12 else None
    actual_mult = (val_b / val_a) if (val_a > 0 and val_b > 0) else None

    corr_note = f"; {corr_desc} r = {r_round:.3f}" if r_round is not None else ""
    ev_summary = (
        f"'{item_a}' = {val_a:g} → '{item_b}' = {val_b:g} "
        + (f"({actual_pct:+.1f}%)" if actual_pct is not None else f"(diff {diff:+g})")
        + f", n = {n}{corr_note}."
    )

    if n < 2 or (claimed_direction is None and claimed_magnitude is None and not claims_causation):
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Insufficient evidence",
            item_a=item_a,
            item_b=item_b,
            claimed_direction=claimed_direction,
            claimed_magnitude=claimed_magnitude,
            claimed_unit=claimed_unit,
            claims_causation=claims_causation,
            actual_val_a=val_a,
            actual_val_b=val_b,
            actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
            actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
            explanation="Statement lacks an explicit quantitative direction or magnitude to verify.",
            evidence_summary=ev_summary,
            sample_size=n,
            pearson_r=r_round,
        )

    # Pure causal statement without quantitative comparison
    if claims_causation and claimed_direction is None and claimed_magnitude is None:
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Insufficient evidence",
            item_a=item_a,
            item_b=item_b,
            claims_causation=True,
            actual_val_a=val_a,
            actual_val_b=val_b,
            actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
            actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
            explanation="Causal claim is not supported by this data alone; controlled or experimental evidence is missing.",
            evidence_summary=ev_summary,
            sample_size=n,
            pearson_r=r_round,
        )

    # Direction contradiction
    if claimed_direction is not None and claimed_direction != actual_dir:
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Contradicted",
            item_a=item_a,
            item_b=item_b,
            claimed_direction=claimed_direction,
            claimed_magnitude=claimed_magnitude,
            claimed_unit=claimed_unit,
            claims_causation=claims_causation,
            actual_val_a=val_a,
            actual_val_b=val_b,
            actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
            actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
            explanation=f"Claim states '{claimed_direction}', whereas the data shows '{actual_dir}' ({val_a:g} → {val_b:g}).",
            evidence_summary=ev_summary,
            sample_size=n,
            pearson_r=r_round,
        )

    # Magnitude check
    mag_status = "ok"
    mag_reason = ""
    if claimed_magnitude is not None:
        if claimed_unit == "percent":
            if actual_pct is None:
                return ExtractedClaimResult(
                    raw_statement=raw_statement,
                    verdict="Insufficient evidence",
                    item_a=item_a,
                    item_b=item_b,
                    claimed_direction=claimed_direction,
                    claimed_magnitude=claimed_magnitude,
                    claimed_unit=claimed_unit,
                    claims_causation=claims_causation,
                    actual_val_a=val_a,
                    actual_val_b=val_b,
                    explanation=f"Percentage change cannot be computed from zero baseline '{item_a}' = 0.",
                    evidence_summary=ev_summary,
                    sample_size=n,
                    pearson_r=r_round,
                )
            expected_pct = abs(claimed_magnitude) if claimed_direction != "decrease" else -abs(claimed_magnitude)
            diff_pp = abs(actual_pct - expected_pct)
            rel_err = diff_pp / max(abs(actual_pct), abs(expected_pct), 1.0)
            if diff_pp > 15.0 and rel_err > 0.25:
                mag_status = "contradicted"
                mag_reason = f"Claimed {expected_pct:+.1f}%, but source data changed {actual_pct:+.1f}% (discrepancy {diff_pp:.1f} pp)."
            elif diff_pp > max(3.0, 0.10 * abs(actual_pct)):
                mag_status = "partial"
                mag_reason = f"Direction matches, but claimed {expected_pct:+.1f}% differs from actual {actual_pct:+.1f}%."
        elif claimed_unit == "times":
            if actual_mult is None:
                return ExtractedClaimResult(
                    raw_statement=raw_statement,
                    verdict="Insufficient evidence",
                    item_a=item_a,
                    item_b=item_b,
                    claimed_direction=claimed_direction,
                    claimed_magnitude=claimed_magnitude,
                    claimed_unit=claimed_unit,
                    claims_causation=claims_causation,
                    actual_val_a=val_a,
                    actual_val_b=val_b,
                    explanation="Multiplier comparison is undefined across zero or negative values.",
                    evidence_summary=ev_summary,
                    sample_size=n,
                    pearson_r=r_round,
                )
            actual_factor = (val_a / val_b) if (claimed_direction == "decrease" and claimed_magnitude >= 1.0) else actual_mult
            diff_x = abs(actual_factor - claimed_magnitude)
            if diff_x > max(0.35, 0.25 * max(actual_factor, claimed_magnitude)):
                mag_status = "contradicted"
                mag_reason = f"Claimed {claimed_magnitude:g}x, while source data ratio is {actual_factor:.2f}x."
            elif diff_x > max(0.10, 0.10 * actual_factor):
                mag_status = "partial"
                mag_reason = f"Direction matches, but claimed {claimed_magnitude:g}x differs modestly from {actual_factor:.2f}x."

    if mag_status == "contradicted":
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Contradicted",
            item_a=item_a,
            item_b=item_b,
            claimed_direction=claimed_direction,
            claimed_magnitude=claimed_magnitude,
            claimed_unit=claimed_unit,
            claims_causation=claims_causation,
            actual_val_a=val_a,
            actual_val_b=val_b,
            actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
            actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
            explanation=mag_reason,
            evidence_summary=ev_summary,
            sample_size=n,
            pearson_r=r_round,
        )

    partial_reasons: list[str] = []
    if mag_status == "partial":
        partial_reasons.append(mag_reason)
    if claims_causation:
        partial_reasons.append("Numerical change matches, but causality is not supported by this data alone.")
    if n < 5:
        return ExtractedClaimResult(
            raw_statement=raw_statement,
            verdict="Insufficient evidence",
            item_a=item_a,
            item_b=item_b,
            claimed_direction=claimed_direction,
            claimed_magnitude=claimed_magnitude,
            claimed_unit=claimed_unit,
            claims_causation=claims_causation,
            actual_val_a=val_a,
            actual_val_b=val_b,
            actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
            actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
            explanation=f"Sample size n = {n} (< 5) is too small to verify broader statistical claims reliably.",
            evidence_summary=ev_summary,
            sample_size=n,
            pearson_r=r_round,
        )
    if n < 10:
        partial_reasons.append(f"Small sample size (n = {n} < 10) reduces statistical reliability.")

    # Check if window subset hides overall opposite trend
    if (first_row > 1 or last_row < n) and n >= 3:
        overall_diff = values_all[-1] - values_all[0]
        overall_dir = "increase" if overall_diff > 1e-9 else ("decrease" if overall_diff < -1e-9 else "no_change")
        if overall_dir != actual_dir and claimed_direction == actual_dir:
            partial_reasons.append(
                f"Claim holds within rows {first_row}–{last_row}, but full dataset ({labels_all[0]} → {labels_all[-1]}) shows {overall_dir}."
            )

    verdict: ClaimVerdictStatus = "Partially supported" if partial_reasons else "Verified"
    explanation = (
        " ".join(partial_reasons)
        if partial_reasons
        else f"Recalculated directly from source data: '{item_a}' ({val_a:g}) to '{item_b}' ({val_b:g}) confirms the stated claim."
    )

    return ExtractedClaimResult(
        raw_statement=raw_statement,
        verdict=verdict,
        item_a=item_a,
        item_b=item_b,
        claimed_direction=claimed_direction,
        claimed_magnitude=claimed_magnitude,
        claimed_unit=claimed_unit,
        claims_causation=claims_causation,
        actual_val_a=val_a,
        actual_val_b=val_b,
        actual_change_pct=round(actual_pct, 2) if actual_pct is not None else None,
        actual_multiplier=round(actual_mult, 3) if actual_mult is not None else None,
        explanation=explanation,
        evidence_summary=ev_summary,
        sample_size=n,
        pearson_r=r_round,
    )


def extract_and_verify_claims(
    text: Optional[str],
    structured_claim: Optional[ClaimInput],
    settings: ChartSettings,
    labels_all: list[str],
    values_all: list[float],
    y2_all: Optional[list[float]],
    x_diag_all: dict,
    first_row: int,
    last_row: int,
) -> list[ExtractedClaimResult]:
    """Extract statistical claim statements from title/caption/text and verify each against source data."""
    results: list[ExtractedClaimResult] = []
    labels_shown = labels_all[first_row - 1 : last_row]

    if text and text.strip():
        for raw_sent in _SENTENCE_SPLIT_RE.split(text.strip()):
            sent = raw_sent.strip()
            if len(sent) < 4:
                continue
            parsed = _parse_single_statement(sent, labels_all, labels_shown)
            if parsed is None:
                continue
            results.append(
                classify_claim_against_data(
                    raw_statement=parsed["raw"],
                    item_a=parsed["item_a"],
                    item_b=parsed["item_b"],
                    claimed_direction=parsed["direction"],
                    claimed_magnitude=parsed["magnitude"],
                    claimed_unit=parsed["unit"],
                    claims_causation=parsed["claims_causation"],
                    settings=settings,
                    labels_all=labels_all,
                    values_all=values_all,
                    y2_all=y2_all,
                    x_diag_all=x_diag_all,
                    first_row=first_row,
                    last_row=last_row,
                )
            )

    if structured_claim is not None:
        mag_str = (
            f" by {structured_claim.magnitude_value:g} {structured_claim.magnitude_unit}"
            if structured_claim.magnitude_value is not None
            else ""
        )
        cause_str = " (causal claim)" if structured_claim.claims_causation else ""
        stmt = (
            f"From {structured_claim.item_a} to {structured_claim.item_b}: "
            f"{structured_claim.direction}{mag_str}{cause_str}"
        )
        results.append(
            classify_claim_against_data(
                raw_statement=stmt,
                item_a=structured_claim.item_a,
                item_b=structured_claim.item_b,
                claimed_direction=structured_claim.direction,
                claimed_magnitude=structured_claim.magnitude_value,
                claimed_unit=structured_claim.magnitude_unit,
                claims_causation=structured_claim.claims_causation,
                settings=settings,
                labels_all=labels_all,
                values_all=values_all,
                y2_all=y2_all,
                x_diag_all=x_diag_all,
                first_row=first_row,
                last_row=last_row,
            )
        )

    return results
