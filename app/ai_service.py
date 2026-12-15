from __future__ import annotations

import importlib.util
import os
from typing import Optional

from app.schemas import AIStatus, Finding


def get_ai_status(narrative_summary: Optional[str] = None) -> AIStatus:
    """Return honest status of optional Gemini synthesis integration without faking API responses."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("VERIVIZ_GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    sdk_installed = importlib.util.find_spec("google.genai") is not None

    if not api_key:
        return AIStatus(
            configured=False,
            provider="deterministic-python-engine",
            model=None,
            required_env_vars=["GEMINI_API_KEY"],
            narrative_summary=narrative_summary,
            note=(
                "All mathematical checks, explainability narratives, uncertainty tests, and WCAG audits "
                "ran deterministically in Python. Set GEMINI_API_KEY on the backend to enable optional "
                "Gemini editorial synthesis."
            ),
        )

    if not sdk_installed:
        return AIStatus(
            configured=False,
            provider="deterministic-python-engine",
            model=None,
            required_env_vars=["google-genai package"],
            narrative_summary=narrative_summary,
            note="GEMINI_API_KEY is set, but the google-genai SDK is not installed.",
        )

    return AIStatus(
        configured=True,
        provider="google-genai",
        model=model_name,
        required_env_vars=[],
        narrative_summary=narrative_summary,
        note=f"Gemini narrative synthesis enabled ({model_name}) alongside deterministic Python math.",
    )


def maybe_synthesize_editorial_brief(
    title: str,
    chart_type: str,
    findings: list[Finding],
    integrity_score: int,
) -> AIStatus:
    """Optionally call Gemini when GEMINI_API_KEY is present; never fabricates AI output."""
    status = get_ai_status()
    if not status.configured:
        return status

    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
        bullets = "\n".join(
            f"- [{f.severity_label}] {f.name}: {f.evidence_text}" for f in findings[:8]
        ) or "- No presentation issues detected."
        prompt = (
            f"Write a neutral, factual 2-sentence editorial summary (no accusation of intent) for a "
            f"{chart_type} chart titled '{title}' with integrity score {integrity_score}/100.\n"
            f"Measured findings:\n{bullets}"
        )
        resp = client.models.generate_content(model=status.model or "gemini-2.5-flash", contents=prompt)
        text = (getattr(resp, "text", None) or "").strip()
        if text:
            return get_ai_status(narrative_summary=text)
    except Exception as exc:
        return AIStatus(
            configured=True,
            provider="google-genai (fallback)",
            model=status.model,
            required_env_vars=[],
            narrative_summary=None,
            note=f"Gemini API call skipped ({exc.__class__.__name__}); deterministic findings shown.",
        )

    return status
