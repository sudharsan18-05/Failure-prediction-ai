"""Build a downloadable PDF assessment report from saved project results."""

from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


_FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("VentureSans", str(_FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("VentureSans-Bold", str(_FONT_DIR / "VeraBd.ttf")))
pdfmetrics.registerFontFamily(
    "VentureSans",
    normal="VentureSans",
    bold="VentureSans-Bold",
    italic="VentureSans",
    boldItalic="VentureSans-Bold",
)


def _text(value: Any, fallback: str = "Not provided") -> str:
    if value is None or value == "":
        value = fallback
    if isinstance(value, (dict, list, tuple)):
        value = "; ".join(str(part) for part in value) if isinstance(value, (list, tuple)) else str(value)
    return escape(str(value)).replace("\n", "<br/>")


def _paragraph(value: Any, style: ParagraphStyle, fallback: str = "Not provided") -> Paragraph:
    return Paragraph(_text(value, fallback), style)


def _bullet_list(items: Any, styles: dict, empty: str = "None recorded") -> list:
    if not items:
        items = [empty]
    result = []
    for item in items:
        if isinstance(item, dict):
            value = item.get("text") or item.get("description") or item.get("title") or str(item)
            refs = item.get("evidence_refs") or item.get("source_ids") or []
            status = item.get("evidence_status")
            suffix = []
            if status:
                suffix.append(f"Evidence: {status}")
            if refs:
                suffix.append(f"References: {', '.join(map(str, refs))}")
            if suffix:
                value = f"{value} ({'; '.join(suffix)})"
        else:
            value = item
        result.append(Paragraph(f"&#8226;&nbsp; {_text(value)}", styles["BodyText"]))
        result.append(Spacer(1, 2))
    return result


def _table(rows: list[list[Any]], widths: list[float], styles: dict) -> Table:
    data = [[_paragraph(cell, styles["TableHeader" if row_index == 0 else "TableCell"])
             for cell in row] for row_index, row in enumerate(rows)]
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ecebfa")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#25205f")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cfd3dc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafd")]),
    ]))
    return table


def _section(title: str, styles: dict) -> list:
    return [Spacer(1, 8), Paragraph(escape(title), styles["Section"])]


def _footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setFont("VentureSans", 8)
    canvas.setFillColor(colors.HexColor("#667085"))
    canvas.drawString(18 * mm, 12 * mm, "VentureAnalyzer | Decision-support report")
    canvas.drawRightString(192 * mm, 12 * mm, f"Page {document.page}")
    canvas.restoreState()


def build_assessment_report(
    project: Any,
    assessment: dict,
    market_analysis: dict | None,
    milestone3: dict | None,
    ml_risk: dict | None,
) -> bytes:
    """Render a multi-section PDF from saved assessment data; never calls Gemini."""
    risk = assessment.get("risk_assessment") or {}
    feasibility = assessment.get("feasibility") or {}
    prediction = assessment.get("success_prediction") or {}
    swot = assessment.get("swot_analysis") or {}
    categories = risk.get("categories") or {}
    metrics = feasibility.get("assessment_metrics") or {}
    market = (market_analysis or {}).get("market_analysis") or {}
    competitors = (market_analysis or {}).get("competitor_analysis") or {}
    quality = (market_analysis or {}).get("quality_metadata") or {}
    recommendations = (milestone3 or {}).get("recommendations") or {}
    mitigations = (milestone3 or {}).get("mitigations") or {}

    base = getSampleStyleSheet()
    styles = {
        "Title": ParagraphStyle("ReportTitle", parent=base["Title"], fontName="VentureSans-Bold", fontSize=22, leading=27, alignment=TA_CENTER, textColor=colors.HexColor("#25205f"), spaceAfter=8),
        "Subtitle": ParagraphStyle("ReportSubtitle", parent=base["Normal"], fontName="VentureSans", fontSize=10, leading=14, alignment=TA_CENTER, textColor=colors.HexColor("#596273"), spaceAfter=14),
        "Section": ParagraphStyle("ReportSection", parent=base["Heading2"], fontName="VentureSans-Bold", fontSize=15, leading=19, textColor=colors.HexColor("#25205f"), spaceBefore=10, spaceAfter=7, keepWithNext=True),
        "Subsection": ParagraphStyle("ReportSubsection", parent=base["Heading3"], fontName="VentureSans-Bold", fontSize=11, leading=14, textColor=colors.HexColor("#303846"), spaceBefore=7, spaceAfter=4, keepWithNext=True),
        "BodyText": ParagraphStyle("ReportBody", parent=base["BodyText"], fontName="VentureSans", fontSize=9, leading=13, spaceAfter=4, splitLongWords=True),
        "TableHeader": ParagraphStyle("ReportTableHeader", parent=base["BodyText"], fontName="VentureSans-Bold", fontSize=8, leading=10),
        "TableCell": ParagraphStyle("ReportTableCell", parent=base["BodyText"], fontName="VentureSans", fontSize=7.5, leading=10, splitLongWords=True),
        "Note": ParagraphStyle("ReportNote", parent=base["BodyText"], fontName="VentureSans", fontSize=8, leading=11, textColor=colors.HexColor("#596273"), backColor=colors.HexColor("#fff8dd"), borderPadding=7, spaceBefore=5, spaceAfter=5),
    }
    story = [
        Spacer(1, 18 * mm),
        _paragraph("Project Assessment Report", styles["Title"]),
        _paragraph(f"{getattr(project, 'project_name', 'Project')} | Project #{getattr(project, 'id', '-')}", styles["Subtitle"]),
        _paragraph("Generated from the latest saved project, market, and assessment records. No new AI generation is run for this report.", styles["Note"]),
    ]

    story += _section("1. Project Overview", styles)
    overview = [
        ["Project name", getattr(project, "project_name", None)],
        ["Project type", getattr(project, "project_type", None)],
        ["Description", getattr(project, "description", None)],
        ["Problem being solved", getattr(project, "problem_being_solved", None)],
        ["Proposed solution", getattr(project, "proposed_solution", None)],
        ["Industry / target customers", f"{getattr(project, 'industry', None) or 'Not provided'} / {getattr(project, 'target_customers', None) or 'Not provided'}"],
        ["Target audience", getattr(project, "target_audience_description", None)],
        ["Geographic scope", getattr(project, "geographic_scope", None) or getattr(project, "location", None)],
        ["Business model", getattr(project, "business_model", None)],
        ["Budget", " ".join(str(value) for value in (getattr(project, "budget", None), getattr(project, "budget_currency", None)) if value is not None)],
        ["Runway", getattr(project, "runway_months", None) if getattr(project, "runway_months", None) is not None else getattr(project, "runway_status", None)],
        ["Current stage / team size / target launch", " / ".join(str(value if value is not None else "Not provided") for value in (getattr(project, "current_stage", None), getattr(project, "team_size", None), getattr(project, "target_launch_months", None)))],
    ]
    story.append(_table([["Project field", "Submitted information"], *overview], [55 * mm, 125 * mm], styles))

    story += _section("2. Market and Competitor Analysis", styles)
    story.append(_paragraph(f"Research status: {(market_analysis or {}).get('research_status', 'Not available')}", styles["BodyText"]))
    for label, value in (("Market summary", market.get("summary")), ("Target market", market.get("target_market_description"))):
        story.append(Paragraph(f"<b>{_text(label)}:</b> {_text(value)}", styles["BodyText"]))
    size = market.get("market_size") or {}
    story.append(Paragraph("<b>Market size:</b> " + "; ".join(f"{name.upper()}: {_text(size.get(name) if size.get(name) is not None else 'Not assessed')}" for name in ("tam", "sam", "som", "cagr_pct")), styles["BodyText"]))
    trends = market.get("growth_trends") or {}
    story.append(Paragraph(f"<b>Growth trend:</b> {_text(trends.get('trend_direction', 'unknown'))} - {_text(trends.get('summary') or 'No trend summary recorded.')}", styles["BodyText"]))
    for label, key in (("Market opportunities", "opportunities"), ("Market challenges", "challenges")):
        story.append(Paragraph(escape(label), styles["Subsection"]))
        story.extend(_bullet_list(market.get(key), styles))
    story.append(Paragraph("Competitors", styles["Subsection"]))
    story.append(_paragraph(f"Status: {competitors.get('status', 'not assessed')}; saturation: {competitors.get('saturation_level', 'unknown')}", styles["BodyText"]))
    competitor_rows = [["Competitor", "Offering / position"]]
    for item in competitors.get("competitors") or []:
        competitor_rows.append([item.get("name", "Unnamed"), item.get("product_or_service") or item.get("positioning") or item.get("description") or "Not provided"])
    if len(competitor_rows) == 1:
        competitor_rows.append(["No verified competitors recorded", ""])
    story.append(_table(competitor_rows, [48 * mm, 132 * mm], styles))
    signals = market_analysis.get("domain_signals") or {} if market_analysis else {}
    if signals:
        story.append(Paragraph("Domain signals", styles["Subsection"]))
        signal_rows = [["Signal", "Level", "Evidence note"]]
        signal_rows.extend([[name.replace("_", " ").title(), value.get("level", "unknown"), value.get("rationale") or value.get("evidence_status", "Not assessed")] for name, value in signals.items()])
        story.append(_table(signal_rows, [42 * mm, 30 * mm, 108 * mm], styles))
    story.append(_paragraph("Research limitations: " + "; ".join(quality.get("research_limitations") or ["None recorded"]), styles["Note"]))

    story += _section("3. Risk Assessment", styles)
    overall = risk.get("overall_risk_score")
    story.append(Paragraph(f"<b>Overall risk:</b> {_text(overall if overall is not None else 'Not assessed')} ({_text(risk.get('risk_level', 'unknown'))}); <b>scoring coverage:</b> {_text(risk.get('scoring_coverage_pct', 0))}%.", styles["BodyText"]))
    risk_rows = [["Category", "Score", "Risk level", "Status", "Factors / missing evidence"]]
    for name, item in categories.items():
        factors = item.get("key_factors") or []
        refs = item.get("evidence_refs") or []
        missing = item.get("missing_information") or []
        details = "; ".join(map(str, factors + ([f"Evidence refs: {', '.join(map(str, refs))}"] if refs else []) + missing))
        risk_rows.append([name.replace("_", " ").title(), item.get("score") if item.get("score") is not None else "Not assessed", item.get("risk_level", "unknown"), item.get("status", "unknown"), details or item.get("explanation", "")])
    if len(risk_rows) == 1:
        risk_rows.append(["No categories returned", "—", "unknown", "not assessed", ""])
    story.append(_table(risk_rows, [30 * mm, 19 * mm, 23 * mm, 32 * mm, 76 * mm], styles))
    story.append(Paragraph(f"<b>Key risk factors:</b> {_text(risk.get('key_risk_factors') or 'None recorded')}", styles["BodyText"]))

    story += _section("4. Feasibility and Success Assessment", styles)
    fscore = feasibility.get("feasibility_score")
    story.append(Paragraph(f"<b>Feasibility:</b> {_text(fscore if fscore is not None else 'Not assessed')} ({_text(feasibility.get('feasibility_level', 'unknown'))}); <b>coverage:</b> {_text(feasibility.get('scoring_coverage_pct', 0))}%.", styles["BodyText"]))
    metric_rows = [["Feasibility metric", "Score", "Status", "Explanation / missing information"]]
    for name, item in metrics.items():
        info = item.get("explanation") or ""
        if item.get("missing_information"):
            info += " Missing: " + "; ".join(item["missing_information"])
        metric_rows.append([name.replace("_", " ").title(), item.get("score") if item.get("score") is not None else "Not assessed", item.get("status", "unknown"), info])
    if len(metric_rows) == 1:
        metric_rows.append(["No metrics returned", "—", "not assessed", ""])
    story.append(_table(metric_rows, [43 * mm, 20 * mm, 34 * mm, 83 * mm], styles))
    story.append(Paragraph(f"<b>Success estimate:</b> {_text(prediction.get('success_probability') if prediction.get('success_probability') is not None else 'Not assessed')}; label: {_text(prediction.get('label', 'unknown'))}; calibrated: {_text(prediction.get('calibrated', False))}. {_text(prediction.get('explanation'))}", styles["BodyText"]))
    if feasibility.get("aggregation_note"):
        story.append(_paragraph(feasibility["aggregation_note"], styles["Note"]))

    story += _section("5. SWOT Analysis", styles)
    for key, title in (("strengths", "Strengths"), ("weaknesses", "Weaknesses"), ("opportunities", "Opportunities"), ("threats", "Threats")):
        story.append(Paragraph(escape(title), styles["Subsection"]))
        story.extend(_bullet_list(swot.get(key), styles))

    story += _section("6. ML Risk Estimate", styles)
    if ml_risk:
        story.append(_paragraph(f"Score: {ml_risk.get('risk_score', 'Not available')}/100; level: {ml_risk.get('risk_level', 'unknown')}; model: {ml_risk.get('model', 'unknown')}.", styles["BodyText"]))
    else:
        story.append(_paragraph("Not included because the optional model or its dependencies are unavailable.", styles["BodyText"]))
    story.append(_paragraph("This estimate is separate from Assessment V2. The model was trained on generated data and is not validated against real project outcomes.", styles["Note"]))

    story += _section("7. Recommendations and Execution Roadmap", styles)
    story.append(_paragraph(recommendations.get("summary"), styles["BodyText"]))
    recs = recommendations.get("recommendations") or []
    if recs:
        for item in recs:
            story.append(KeepTogether([
                Paragraph(f"<b>{_text(item.get('title'))}</b> — Priority: {_text(item.get('priority'))}", styles["Subsection"]),
                _paragraph(f"Problem: {item.get('problem')}", styles["BodyText"]),
                _paragraph(f"Action: {item.get('action')}", styles["BodyText"]),
                _paragraph(f"Expected outcome: {item.get('expected_outcome')}", styles["BodyText"]),
            ]))
    else:
        story.extend(_bullet_list([], styles, "Recommendations have not been generated."))
    story.append(Paragraph("Execution roadmap", styles["Subsection"]))
    story.extend(_bullet_list(recommendations.get("execution_roadmap"), styles, "No roadmap recorded."))

    story += _section("8. Risk Mitigations", styles)
    mitigation_items = mitigations.get("mitigations") or []
    if mitigation_items:
        for item in mitigation_items:
            story.append(KeepTogether([
                Paragraph(f"<b>{_text(item.get('risk'))}</b> — {_text(item.get('priority'))} priority", styles["Subsection"]),
                _paragraph(f"Strategy: {item.get('strategy')}", styles["BodyText"]),
                _paragraph(f"Expected outcome: {item.get('expected_outcome')}", styles["BodyText"]),
                _paragraph(f"Success measure: {item.get('success_metric')}", styles["BodyText"]),
                Paragraph("Action steps", styles["TableHeader"]),
                *_bullet_list(item.get("action_steps"), styles),
            ]))
    else:
        story.extend(_bullet_list([], styles, "Mitigations have not been generated."))

    story += _section("9. Assumptions, Limitations, and Information Needed", styles)
    for label, items in (("Assumptions", assessment.get("assumptions")), ("Limitations", assessment.get("limitations")), ("Information needed", assessment.get("missing_information"))):
        story.append(Paragraph(escape(label), styles["Subsection"]))
        story.extend(_bullet_list(items, styles))
    story.append(_paragraph("Scores are decision-support outputs based on the available project information. The success estimate is not a calibrated probability. Missing evidence should be collected before making high-impact decisions.", styles["Note"]))

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm, topMargin=15 * mm, bottomMargin=20 * mm, title=f"Assessment Report - {getattr(project, 'project_name', 'Project')}", author="VentureAnalyzer")
    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return output.getvalue()
