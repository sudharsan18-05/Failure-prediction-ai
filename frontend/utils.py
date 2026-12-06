import html
import json
import os
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")

STYLES = """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@600;700;800&display=swap');
:root { --ink:#172033; --muted:#667085; --line:#E6E8EC; --paper:#FCFBF9; --panel:#FFFFFF; --accent:#5146D8; --nav:#111827; }
html, body, [class*="css"] { font-family:'DM Sans', sans-serif; color:var(--ink); }
body { background:var(--paper); }
section[data-testid="stSidebar"] {
    background: #111827;
}
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
    color: #C9D2E3;
}
section[data-testid="stSidebar"] hr {
    border-color: rgba(255, 255, 255, 0.12);
}
section[data-testid="stSidebar"] .stButton button {
    border-radius: 8px;
    font-weight: 600;
    min-height: 2.5rem;
}
section[data-testid="stSidebar"] button[kind="secondary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {
    background: rgba(255, 255, 255, 0.04);
    color: #E8EDF5;
    border: 1px solid rgba(255, 255, 255, 0.16);
}
section[data-testid="stSidebar"] button[kind="primary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {
    background: #4F46E5;
    color: #FFFFFF;
    border: 1px solid #4F46E5;
}
.block-container {
    padding-top: 2.5rem;
    padding-bottom: 3.5rem;
    max-width: 1180px;
}
.va-brand-lockup { display:flex; gap:10px; align-items:center; margin-bottom:20px; }
.va-mark { display:grid; place-items:center; width:34px; height:34px; border-radius:9px; background:#6C63E8; color:#fff; font:800 12px Manrope,sans-serif; letter-spacing:-.06em; }
.va-brand {
    color: #FFFFFF;
    font-size: 1.3rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    line-height: 1.2;
}
.va-brand-sub {
    color: #A9B4CC;
    font-size: 0.86rem;
    margin: 4px 0 18px;
}
.va-nav-label {
    color: #8B97B3;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-bottom: 8px;
}
.va-status {
    display: flex;
    align-items: center;
    gap: 8px;
    color: #D5DCEC;
    font-size: 0.86rem;
    font-weight: 600;
}
.va-status span {
    width: 8px;
    height: 8px;
    border-radius: 99px;
    display: inline-block;
}
.va-kicker {
    color: #5B55C9;
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin: 0 0 4px;
}
.va-title {
    color: #172033;
    font-family:Manrope,sans-serif;
    font-size: 2.35rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.15;
    margin: 0 0 2px;
}
.va-result-title {
    color: #1B2430;
    font-size: 1.45rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    margin: 0.4rem 0 0.2rem;
}
.va-score {
    text-align: center;
    padding: 20px 16px 16px;
    border: 2px solid #E5E7EB;
    border-radius: 10px;
    background: #FFFFFF;
    box-shadow:0 2px 12px rgba(16,24,40,.04);
}
.va-score-label {
    color: #64748B;
    font-size: 0.82rem;
    font-weight: 600;
}
.va-score-value {
    font-size: 3rem;
    font-weight: 700;
    line-height: 1.1;
    margin: 4px 0;
}
.va-score-caption {
    font-size: 0.92rem;
    font-weight: 700;
}
.va-swot {
    border-radius: 10px;
    padding: 16px 16px 10px;
    min-height: 168px;
}
.va-swot-title {
    font-weight: 700;
    font-size: 1rem;
}
.va-swot ul {
    margin: 8px 0 0 18px;
    padding: 0;
}
.va-footer {
    text-align: center;
    color: #64748B;
    font-size: 0.8rem;
    margin: 0;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border:1px solid #E6E8EC;
    border-radius: 10px;
    box-shadow:0 2px 10px rgba(16,24,40,.025);
}
.va-page-intro { color:#667085; max-width:700px; margin-top:0; }
.va-section-label { color:#667085; font-size:.72rem; font-weight:700; letter-spacing:.09em; text-transform:uppercase; margin:0 0 4px; }
.va-stat { padding:16px 18px; border:1px solid #E6E8EC; border-radius:10px; background:#fff; }
.va-stat-label { color:#667085; font-size:.78rem; font-weight:600; }
.va-stat-value { color:#172033; font:700 1.5rem Manrope,sans-serif; margin-top:4px; }
.va-table-note { color:#667085; font-size:.84rem; margin:0 0 10px; }
.va-empty { border:1px dashed #CBD0D8; border-radius:10px; padding:34px; text-align:center; background:#fff; }
.va-callout { border-left:3px solid #5B55C9; background:#F5F4FF; padding:12px 14px; border-radius:0 8px 8px 0; color:#37336F; }
div[data-testid="stDataFrame"] { border:1px solid #E6E8EC; border-radius:8px; overflow:hidden; }
.stButton button { border-radius:8px; font-weight:600; }
label[data-testid="stWidgetLabel"] p { font-weight:600; color:#344054; }
</style>
"""


def inject_styles():
    st.markdown(STYLES, unsafe_allow_html=True)


def page_header(title: str, description: str):
    st.markdown(
        f"<p class='va-kicker'>VentureAnalyzer</p>"
        f"<h1 class='va-title'>{html.escape(title)}</h1>",
        unsafe_allow_html=True,
    )
    st.markdown(f"<p class='va-page-intro'>{html.escape(description)}</p>", unsafe_allow_html=True)


def score_card(label: str, value: str, caption: str, color: str):
    st.markdown(
        f"<div class='va-score' style='border-color:{html.escape(color)}'>"
        f"<div class='va-score-label'>{html.escape(label)}</div>"
        f"<div class='va-score-value' style='color:{html.escape(color)}'>{html.escape(value)}</div>"
        f"<div class='va-score-caption' style='color:{html.escape(color)}'>{html.escape(caption)}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def count_chart(title: str, labels, values):
    if not values or not any(values):
        return
    try:
        import pandas as pd
    except ImportError:
        return
    frame = pd.DataFrame({"Category": list(labels), "Count": list(values)})
    st.markdown(f"**{html.escape(title)}**")
    try:
        st.bar_chart(frame, x="Category", y="Count", height=240)
    except TypeError:
        st.bar_chart(frame.set_index("Category"))


def call_api(path, method="GET", data=None, timeout=15):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = Request(f"{API_URL}{path}", data=body, headers=headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _badge(label: str, color: str) -> str:
    return (
        f'<span style="background-color:{color};color:white;border-radius:999px;'
        f'padding:4px 10px;font-size:0.75rem;font-weight:600;letter-spacing:0.01em">'
        f"{html.escape(label)}</span>"
    )


def confidence_badge(level: str) -> str:
    colors = {"high": "#15803D", "medium": "#D97706", "low": "#DC2626"}
    label = str(level or "unknown")
    color = colors.get(label.lower(), "#6B7280")
    return _badge(label.title(), color)


def status_badge(status: str) -> str:
    colors = {
        "found": "#15803D",
        "complete": "#15803D",
        "partial": "#D97706",
        "insufficient": "#6B7280",
        "unavailable": "#6B7280",
        "pending": "#4F46E5",
        "failed": "#DC2626",
    }
    label = str(status or "unknown")
    color = colors.get(label.lower(), "#6B7280")
    return _badge(label.title(), color)


def _label(key: str) -> str:
    return key.replace("_", " ").strip().title()


def _valid_url(value) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _render_list(items):
    if not items:
        st.caption("None provided")
    elif all(not isinstance(item, dict) for item in items):
        for item in items:
            st.markdown(f"- {item}")
    else:
        for item in items:
            if isinstance(item, dict):
                for key, value in item.items():
                    if value is None or value == "":
                        continue
                    if key in {"source", "source_url", "url"} and _valid_url(value):
                        st.markdown(f"[Source]({value})")
                    elif isinstance(value, (str, int, float, bool)):
                        st.markdown(f"**{_label(key)}:** {value}")
                    elif isinstance(value, list):
                        st.markdown(f"**{_label(key)}**")
                        _render_list(value)
            else:
                st.markdown(f"- {item}")


def _confidence_counts(analysis, market, competition):
    found = []
    overall = analysis.get("overall_confidence")
    if overall:
        found.append(str(overall))
    size = market.get("market_size") or {}
    if size.get("confidence"):
        found.append(str(size["confidence"]))
    for trend in market.get("growth_trends") or []:
        if isinstance(trend, dict) and trend.get("confidence"):
            found.append(str(trend["confidence"]))
    for competitor in competition.get("competitors") or []:
        if isinstance(competitor, dict) and competitor.get("confidence"):
            found.append(str(competitor["confidence"]))

    order = ("high", "medium", "low")
    counts = {name: 0 for name in order}
    other = 0
    for label in found:
        key = label.lower()
        if key in counts:
            counts[key] += 1
        else:
            other += 1
    labels = ["High", "Medium", "Low"]
    values = [counts["high"], counts["medium"], counts["low"]]
    if other:
        labels.append("Other")
        values.append(other)
    return labels, values


def _source_registry(analysis):
    return {
        item.get("source_id"): item
        for item in (analysis.get("quality_metadata") or {}).get("sources", [])
        if isinstance(item, dict) and item.get("source_id")
    }


def _source_links(source_ids, sources):
    links = []
    for source_id in source_ids or []:
        source = sources.get(source_id) or {}
        url = source.get("url")
        title = source.get("title") or source_id
        if _valid_url(str(url)):
            links.append(f"[{html.escape(str(title))}]({html.escape(str(url))})")
        else:
            links.append(html.escape(str(source_id)))
    return ", ".join(links)


def _render_v2_finding(finding, sources):
    if not isinstance(finding, dict):
        st.write(finding)
        return
    title = finding.get("title") or "Finding"
    st.markdown(f"**{html.escape(str(title))}**")
    if finding.get("description"):
        st.write(finding["description"])
    metadata = []
    if finding.get("evidence_status"):
        metadata.append(f"Evidence: {finding['evidence_status']}")
    if finding.get("confidence_level"):
        metadata.append(f"Confidence: {finding['confidence_level']}")
    if metadata:
        st.caption(" · ".join(metadata))
    if finding.get("source_ids"):
        st.markdown(f"Sources: {_source_links(finding['source_ids'], sources)}")
    for limitation in finding.get("limitations") or []:
        st.caption(f"Limitation: {limitation}")


def _show_analysis_v2(analysis: dict, project_name=None, analysis_status="complete"):
    market = analysis.get("market_analysis") or {}
    competition = analysis.get("competitor_analysis") or {}
    quality = analysis.get("quality_metadata") or {}
    sources = _source_registry(analysis)
    title = project_name or f"Project #{analysis.get('project_id', '')}".strip()

    st.markdown(f"<h2 class='va-result-title'>{html.escape(title)}</h2>", unsafe_allow_html=True)
    status_col, research_col, confidence_col = st.columns(3)
    with status_col:
        with st.container(border=True):
            st.caption("Analysis status")
            st.markdown(status_badge(analysis_status), unsafe_allow_html=True)
    with research_col:
        with st.container(border=True):
            st.caption("Research")
            st.markdown(status_badge(analysis.get("research_status")), unsafe_allow_html=True)
    with confidence_col:
        with st.container(border=True):
            st.caption("Evidence confidence")
            st.markdown(confidence_badge(quality.get("overall_confidence_level")), unsafe_allow_html=True)

    if market.get("summary"):
        with st.container(border=True):
            st.subheader("Executive Summary")
            st.write(market["summary"])

    left, right = st.columns([1.15, 0.85])
    with left:
        st.header("Market Analysis")
        if market.get("target_market_description"):
            st.subheader("Target Customers")
            st.write(market["target_market_description"])

        market_size = market.get("market_size") or {}
        estimates = [(key.upper(), market_size.get(key)) for key in ("tam", "sam", "som")]
        if any(value for _, value in estimates) or market_size.get("cagr_pct") is not None:
            st.subheader("Market Size")
            cols = st.columns(3)
            for col, (label, estimate) in zip(cols, estimates):
                with col:
                    if estimate:
                        value = estimate.get("value_usd") or estimate.get("value")
                        currency = "USD" if estimate.get("value_usd") is not None else estimate.get("currency") or ""
                        st.markdown(f"<div class='va-stat'><div class='va-stat-label'>{label}</div><div class='va-stat-value'>{html.escape(str(value)) if value is not None else 'N/A'} {html.escape(str(currency))}</div></div>", unsafe_allow_html=True)
                        if estimate.get("source_ids"):
                            st.caption(f"Sources: {_source_links(estimate['source_ids'], sources)}")
                    else:
                        st.markdown(f"<div class='va-stat'><div class='va-stat-label'>{label}</div><div class='va-stat-value'>N/A</div></div>", unsafe_allow_html=True)
            if market_size.get("cagr_pct") is not None:
                st.caption(f"CAGR: {market_size['cagr_pct']}% {market_size.get('cagr_period') or ''}")

        trends = market.get("growth_trends") or {}
        if trends.get("summary") or trends.get("yearly_series"):
            st.subheader("Growth Trends")
            if trends.get("summary"):
                st.write(trends["summary"])
            observations = trends.get("yearly_series") or []
            if observations:
                st.dataframe(observations, use_container_width=True, hide_index=True)

        for key, heading in (("opportunities", "Growth Opportunities"), ("challenges", "Market Challenges")):
            findings = market.get(key) or []
            if findings:
                st.subheader(heading)
                for finding in findings:
                    with st.container(border=True):
                        _render_v2_finding(finding, sources)

        domains = analysis.get("domain_signals") or {}
        if domains:
            st.subheader("Domain Signals")
            rows = [{"Signal": _label(name), "Level": (value or {}).get("level", "unknown"), "Rationale": (value or {}).get("rationale", "")} for name, value in domains.items()]
            st.dataframe(rows, use_container_width=True, hide_index=True)

    with right:
        st.header("Competitor Analysis")
        st.markdown(status_badge(competition.get("status")), unsafe_allow_html=True)
        if competition.get("status_reason"):
            st.write(competition["status_reason"])
        if competition.get("saturation_level"):
            st.caption(f"Saturation: {competition['saturation_level']}")
        for competitor in competition.get("competitors") or []:
            with st.container(border=True):
                st.markdown(f"**{html.escape(str(competitor.get('name') or 'Competitor'))}**")
                for key in ("competitor_type", "product_or_service", "positioning", "key_advantage", "key_gap", "market_position_description"):
                    if competitor.get(key):
                        st.markdown(f"**{_label(key)}:** {competitor[key]}")
                if competitor.get("source_ids"):
                    st.markdown(f"Sources: {_source_links(competitor['source_ids'], sources)}")
        diff = competition.get("differentiation_assessment") or {}
        if diff:
            st.subheader("Differentiation")
            st.write(diff.get("rationale") or "No differentiation rationale returned.")
            st.caption(f"Level: {diff.get('level', 'unknown')}")

    st.divider()
    missing = list(dict.fromkeys((quality.get("missing_information") or []) + (analysis.get("missing_information") or [])))
    assumptions = list(dict.fromkeys((quality.get("assumptions") or []) + (analysis.get("assumptions") or [])))
    missing_col, assumptions_col = st.columns(2)
    with missing_col:
        with st.container(border=True):
            st.subheader("Information Needed")
            _render_list(missing or ["None identified"])
    with assumptions_col:
        with st.container(border=True):
            st.subheader("Assumptions & Limitations")
            _render_list(assumptions or ["None identified"])
            for limitation in quality.get("research_limitations") or []:
                st.caption(limitation)

    if sources:
        st.subheader("Sources & Evidence")
        for source_id, source in sources.items():
            url = source.get("url")
            if _valid_url(str(url)):
                st.markdown(f"- [{html.escape(str(source.get('title') or source_id))}]({html.escape(str(url))})")
            else:
                st.markdown(f"- {html.escape(str(source.get('title') or source_id))}")

    with st.expander("Developer: Raw Analysis JSON", expanded=False):
        st.json(analysis)


def show_analysis(analysis: dict, project_name=None, analysis_status="complete"):
    analysis = analysis if isinstance(analysis, dict) else {}
    if analysis.get("schema_version") == "2.0" and "quality_metadata" in analysis:
        return _show_analysis_v2(analysis, project_name, analysis_status)
    market = analysis.get("market_analysis") or {}
    competition = analysis.get("competitor_analysis") or {}
    sources = []
    title = project_name or f"Project #{analysis.get('project_id', '')}".strip()

    st.markdown(f"<h2 class='va-result-title'>{html.escape(title)}</h2>", unsafe_allow_html=True)
    st.caption("Project analysis overview")
    status_col, confidence_col, model_col = st.columns(3)
    with status_col:
        with st.container(border=True):
            st.caption("Status")
            st.markdown(status_badge(analysis_status), unsafe_allow_html=True)
    with confidence_col:
        with st.container(border=True):
            st.caption("Overall confidence")
            st.markdown(
                confidence_badge(analysis.get("overall_confidence")),
                unsafe_allow_html=True,
            )
    with model_col:
        with st.container(border=True):
            st.caption("Model")
            st.write(analysis.get("model") or "Not provided")

    chart_labels, chart_values = _confidence_counts(analysis, market, competition)
    if any(chart_values):
        count_chart("Confidence signals in this analysis", chart_labels, chart_values)

    summary = market.get("market_summary")
    if summary:
        with st.container(border=True):
            st.subheader("Executive Summary")
            st.write(summary)

    st.divider()
    left, right = st.columns([1.15, 0.85])
    with left:
        st.header("Market Analysis")
        if market.get("target_market_description"):
            st.subheader("Target Customers")
            st.write(market["target_market_description"])

        size = market.get("market_size") or {}
        if any(size.get(key) is not None for key in ("value", "unit", "source", "confidence")):
            st.subheader("Market Size")
            with st.container(border=True):
                if size.get("value") is not None:
                    st.markdown(
                        f"<div class='va-score-value' style='font-size:1.8rem;color:#1B2430'>"
                        f"{html.escape(str(size['value']))} {html.escape(str(size.get('unit') or ''))}</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    st.caption("No market-size estimate provided")
                if size.get("confidence"):
                    st.markdown(confidence_badge(size["confidence"]), unsafe_allow_html=True)
                if size.get("source"):
                    if _valid_url(size["source"]):
                        st.markdown(f"[View source]({size['source']})")
                        sources.append(("Market size", size["source"]))
                    else:
                        st.caption(f"Source: {size['source']}")

        trends = market.get("growth_trends") or []
        if trends:
            st.subheader("Growth Trends")
            for trend in trends:
                with st.container(border=True):
                    if trend.get("trend"):
                        st.markdown(f"**{trend['trend']}**")
                    if trend.get("evidence"):
                        st.write(trend["evidence"])
                    if trend.get("confidence"):
                        st.markdown(confidence_badge(trend["confidence"]), unsafe_allow_html=True)
                    if trend.get("source_url") and _valid_url(trend["source_url"]):
                        st.markdown(f"[Evidence source]({trend['source_url']})")
                        sources.append((trend.get("trend") or "Growth trend", trend["source_url"]))

        opportunities = market.get("opportunities") or []
        if opportunities:
            st.subheader("Growth Opportunities")
            _render_list(opportunities)

        if market.get("data_date_range"):
            st.caption(f"Data period: {market['data_date_range']}")

    with right:
        st.header("Risks & Challenges")
        challenges = market.get("challenges") or []
        if not challenges:
            st.caption("No challenges were provided in this analysis.")
        for challenge in challenges:
            with st.container(border=True):
                if isinstance(challenge, dict):
                    title = challenge.get("challenge") or challenge.get("title")
                    if title:
                        st.markdown(f"**{title}**")
                    for key, value in challenge.items():
                        if key in {"challenge", "title"} or value is None or value == "":
                            continue
                        if key in {"source", "source_url", "url"} and _valid_url(value):
                            st.markdown(f"[Supporting source]({value})")
                            sources.append((title or "Challenge", value))
                        elif key.lower() in {"severity", "impact"}:
                            st.markdown(
                                f'<span style="background:#6B7280;color:white;border-radius:999px;'
                                f'padding:4px 10px;font-size:0.75rem;font-weight:600">'
                                f'{html.escape(_label(key))}: {html.escape(str(value))}</span>',
                                unsafe_allow_html=True,
                            )
                        elif isinstance(value, (str, int, float, bool)):
                            st.markdown(f"**{_label(key)}:** {value}")
                else:
                    st.write(challenge)

        st.header("Competitor Analysis")
        st.markdown(status_badge(competition.get("status")), unsafe_allow_html=True)
        if competition.get("status_reason"):
            st.write(competition["status_reason"])
        competitors = competition.get("competitors") or []
        if not competitors:
            st.info("Insufficient verified competitor information is available.")
        for competitor in competitors:
            with st.container(border=True):
                name = competitor.get("name") or "Competitor"
                if _valid_url(competitor.get("source_url")):
                    st.markdown(f"### [{name}]({competitor['source_url']})")
                    sources.append((name, competitor["source_url"]))
                else:
                    st.markdown(f"### {name}")
                for key in (
                    "description",
                    "positioning",
                    "products_or_services",
                    "strengths",
                    "weaknesses",
                    "gaps",
                ):
                    value = competitor.get(key)
                    if value:
                        st.markdown(f"**{_label(key)}**")
                        _render_list(value if isinstance(value, list) else [value])
                if competitor.get("confidence"):
                    st.markdown(confidence_badge(competitor["confidence"]), unsafe_allow_html=True)
                if "verified_from_search" in competitor:
                    st.caption(
                        "Verified from search"
                        if competitor["verified_from_search"]
                        else "Not verified from search"
                    )

        comparison = competition.get("comparison") or []
        if comparison:
            st.subheader("Competitive Comparison")
            if all(isinstance(row, dict) for row in comparison):
                st.dataframe(comparison, use_container_width=True, hide_index=True)
            else:
                _render_list(comparison)

        for key, heading in (
            ("competitive_advantages", "Competitive Strengths"),
            ("competitive_gaps", "Competitive Gaps"),
        ):
            values = competition.get(key) or []
            if values:
                st.subheader(heading)
                _render_list(values)

    st.divider()
    missing = analysis.get("missing_information") or []
    assumptions = analysis.get("assumptions") or []
    missing_col, assumptions_col = st.columns(2)
    with missing_col:
        with st.container(border=True):
            st.subheader("Information Needed")
            if missing:
                st.warning("These project details are missing or uncertain.")
                _render_list(missing)
            else:
                st.write("None identified")
    with assumptions_col:
        with st.container(border=True):
            st.subheader("Assumptions")
            if assumptions:
                st.caption("AI-generated assumptions — validate these before relying on them.")
                _render_list(assumptions)
            else:
                st.write("None identified")

    if sources:
        st.subheader("Sources & Evidence")
        for label, source in sources:
            st.markdown(f"- [{label}]({source})")

    with st.expander("Developer: Raw Analysis JSON", expanded=False):
        st.json(analysis)
