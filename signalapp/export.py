"""Exports: cohort CSV and a shareable one-pager PDF per company."""
from __future__ import annotations

import pandas as pd
from fpdf import FPDF

from .models import Company, CompositeScore, SourceResult
from .scoring import SIGNAL_LABELS


def cohort_csv(
    companies: list[Company],
    all_results: dict[str, dict[str, SourceResult]],
    scores: dict[str, CompositeScore],
) -> bytes:
    rows = []
    for c in companies:
        results = all_results.get(c.id, {})
        score = scores.get(c.id)
        row: dict = {
            "company": c.name,
            "domain": c.domain,
            "sector": c.sector,
            "stage": c.stage,
            "score": round(score.total, 1) if score and score.total is not None else None,
        }
        if score:
            for p in score.parts:
                row[f"score_{p.signal}"] = round(p.score, 1) if p.score is not None else None
        for source_name, r in results.items():
            if r.ok:
                for k, v in r.metrics.items():
                    row[f"{source_name}_{k}"] = v
        rows.append(row)
    df = pd.DataFrame(rows)
    return df.to_csv(index=False).encode()


def _latin1(text: str) -> str:
    """fpdf2 core fonts are latin-1 only."""
    return text.encode("latin-1", "replace").decode("latin-1")


def company_pdf(
    company: Company,
    results: dict[str, SourceResult],
    score: CompositeScore | None,
    summary: str | None,
) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 22)
    pdf.cell(0, 12, _latin1(company.name), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100)
    meta = " | ".join(filter(None, [company.domain, company.sector, company.stage,
                                    f"~{company.headcount} people" if company.headcount else None]))
    if meta:
        pdf.cell(0, 6, _latin1(meta), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.ln(4)

    if score and score.total is not None:
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 8, f"Signal Score: {score.total:.0f} / 100", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        # breakdown bars
        pdf.set_font("Helvetica", "", 10)
        bar_x, bar_w = 65, 90
        for p in score.parts:
            if p.score is None:
                continue
            label = SIGNAL_LABELS.get(p.signal, p.signal)
            y = pdf.get_y()
            pdf.cell(55, 6, _latin1(f"{label} ({p.weight:.0f}%)"))
            pdf.set_fill_color(230)
            pdf.rect(bar_x, y + 1, bar_w, 4, "F")
            pdf.set_fill_color(37, 99, 235)
            pdf.rect(bar_x, y + 1, bar_w * p.score / 100, 4, "F")
            pdf.set_xy(bar_x + bar_w + 3, y)
            pdf.cell(0, 6, f"{p.score:.0f}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    if summary:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Assessment", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 5, _latin1(summary), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Raw Signals", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for source_name, r in results.items():
        if r.ok and r.metrics:
            metrics = ", ".join(f"{k}={v}" for k, v in r.metrics.items() if v is not None)
            pdf.multi_cell(0, 5, _latin1(f"{source_name}: {metrics or 'no data'}"),
                           new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.multi_cell(0, 5, _latin1(f"{source_name}: {r.error or 'no data'}"),
                           new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())
