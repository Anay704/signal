"""One-paragraph AI company summaries via the Anthropic API."""
from __future__ import annotations

import json

import anthropic

from .config import settings
from .models import Company, CompositeScore, SourceResult


def summarize_company(
    company: Company,
    results: dict[str, SourceResult],
    score: CompositeScore | None,
) -> str:
    if not settings.anthropic_api_key:
        return "Set ANTHROPIC_API_KEY in .env to enable AI summaries."

    signals = {
        name: {"ok": r.ok, "metrics": r.metrics, "error": r.error}
        for name, r in results.items()
    }
    score_block = ""
    if score and score.total is not None:
        breakdown = {p.signal: round(p.score, 1) for p in score.parts if p.score is not None}
        score_block = f"\nComposite score: {score.total:.1f}/100. Breakdown: {json.dumps(breakdown)}"

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    try:
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=400,
            system=(
                "You are an analyst at an early-stage venture fund. Given raw tracking "
                "signals for a startup, write exactly one paragraph (4-6 sentences) "
                "assessing its momentum: what the signals say, what stands out positively "
                "or negatively, and what an investor should watch next. Plain prose, no "
                "headers or bullets. Be concrete — cite the actual numbers. If signals "
                "are missing, don't speculate about them."
            ),
            messages=[{
                "role": "user",
                "content": (
                    f"Company: {company.name}"
                    f"{' (' + company.domain + ')' if company.domain else ''}"
                    f"{' — sector: ' + company.sector if company.sector else ''}"
                    f"{' — stage: ' + company.stage if company.stage else ''}"
                    f"{score_block}\n\nRaw signals:\n{json.dumps(signals, default=str, indent=2)}"
                ),
            }],
        )
        if response.stop_reason == "refusal":
            return "Summary unavailable (request declined)."
        return next((b.text for b in response.content if b.type == "text"), "").strip()
    except anthropic.APIError as e:
        return f"Summary failed: {e.__class__.__name__}: {getattr(e, 'message', e)}"
