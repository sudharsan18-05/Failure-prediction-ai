import html
import json
from urllib.error import HTTPError, URLError

import streamlit as st

from frontend.utils import call_api, page_header, score_card


LEVEL_COLORS = {
    "low": "#15803D",
    "moderate": "#D97706",
    "high": "#DC2626",
    "critical": "#991B1B",
    "unknown": "#6B7280",
}
STATUS_COLORS = {
    "assessed": "#15803D",
    "partially_assessed": "#D97706",
    "insufficient_information": "#6B7280",
    "complete": "#15803D",
    "partial": "#D97706",
    "unknown": "#6B7280",
}
SWOT_BOXES = [
    ("strengths", "Strengths", "#ECFDF3", "#166534"),
    ("weaknesses", "Weaknesses", "#FEF2F2", "#991B1B"),
    ("opportunities", "Opportunities", "#EEF2FF", "#3730A3"),
    ("threats", "Threats", "#FFFBEB", "#92400E"),
]


def _detail(error: HTTPError) -> str:
    try:
        detail = json.loads(error.read().decode("utf-8")).get("detail", "Request failed")
        return detail if isinstance(detail, str) else json.dumps(detail)
    except (ValueError, UnicodeDecodeError, AttributeError):
        return "Request failed"


def _badge(label, color):
    return (
        f"<span style='background:{color};color:white;border-radius:999px;"
        f"padding:4px 10px;font-size:.75rem;font-weight:600'>"
        f"{html.escape(str(label or 'Unknown').replace('_', ' ').title())}</span>"
    )


def _score(value):
    return "N/A" if value is None else f"{value:.0f}"


def _items(values):
    if not values:
        return "<li>No data returned</li>"
    rendered = []
    for item in values:
        if isinstance(item, dict):
            text = item.get("text") or item.get("title") or item.get("description") or "Unlabeled point"
            evidence = item.get("evidence_status")
            refs = item.get("evidence_refs") or []
            suffix = []
            if evidence:
                suffix.append(str(evidence).replace("_", " "))
            if refs:
                suffix.append("sources: " + ", ".join(str(ref) for ref in refs))
            detail = f" <small>({' · '.join(suffix)})</small>" if suffix else ""
            rendered.append(f"<li>{html.escape(str(text))}{detail}</li>")
        else:
            rendered.append(f"<li>{html.escape(str(item))}</li>")
    return "".join(rendered)


def _swot_card(title, values, bg, fg):
    st.markdown(
        f"<div class='va-swot' style='background:{bg};color:{fg}'>"
        f"<div class='va-swot-title'>{html.escape(title)}</div>"
        f"<ul>{_items(values)}</ul></div>",
        unsafe_allow_html=True,
    )


def show_assessment(response: dict):
    result = response.get("result", response) if isinstance(response, dict) else {}
    result = result if isinstance(result, dict) else {}
    risk = result.get("risk_assessment") or {}
    feasibility = result.get("feasibility") or {}
    prediction = result.get("success_prediction") or {}
    swot = result.get("swot_analysis") or {}

    risk_level = risk.get("risk_level") or "unknown"
    risk_color = LEVEL_COLORS.get(risk_level, LEVEL_COLORS["unknown"])
    feasibility_level = feasibility.get("feasibility_level") or "unknown"
    feasibility_color = STATUS_COLORS.get(feasibility_level, "#5146D8")
    probability = prediction.get("success_probability")

    st.markdown("<p class='va-section-label'>Assessment V2 · Decision overview</p>", unsafe_allow_html=True)
    cols = st.columns(3)
    with cols[0]:
        score_card("Overall Risk Score", _score(risk.get("overall_risk_score")), risk_level.upper(), risk_color)
        if risk.get("overall_risk_score") is not None:
            st.progress(max(0.0, min(1.0, risk["overall_risk_score"] / 100)))
    with cols[1]:
        score_card("Feasibility Score", _score(feasibility.get("feasibility_score")), feasibility_level, feasibility_color)
        if feasibility.get("feasibility_score") is not None:
            st.progress(max(0.0, min(1.0, feasibility["feasibility_score"] / 100)))
    with cols[2]:
        score_card("Success Index", _score(probability), prediction.get("label", "unknown"), "#5146D8")
        if probability is not None:
            st.progress(max(0.0, min(1.0, probability / 100)))

    if risk.get("scoring_coverage_pct") is not None or feasibility.get("scoring_coverage_pct") is not None:
        st.caption(
            f"Coverage · Risk: {risk.get('scoring_coverage_pct', 'N/A')}% · "
            f"Feasibility: {feasibility.get('scoring_coverage_pct', 'N/A')}%"
        )

    st.subheader("Risk Categories")
    categories = risk.get("categories") or {}
    if not categories:
        st.info("No risk categories were returned.")
    for category, item in categories.items():
        item = item or {}
        color = LEVEL_COLORS.get(item.get("risk_level", "unknown"), LEVEL_COLORS["unknown"])
        with st.container(border=True):
            top = st.columns([1.2, .55, .8])
            with top[0]:
                st.markdown(f"**{html.escape(category.replace('_', ' ').title())}**")
            with top[1]:
                st.markdown(_badge(item.get("status"), STATUS_COLORS.get(item.get("status"), "#6B7280")), unsafe_allow_html=True)
            with top[2]:
                st.markdown(f"<strong style='color:{color}'>{_score(item.get('score'))} · {html.escape(str(item.get('risk_level', 'unknown')).title())}</strong>", unsafe_allow_html=True)
            if item.get("explanation"):
                st.write(item["explanation"])
            if item.get("key_factors"):
                st.markdown("**Key factors**")
                for factor in item["key_factors"]:
                    st.markdown(f"- {factor}")
            if item.get("missing_information"):
                st.caption("Missing: " + ", ".join(item["missing_information"]))

    if risk.get("key_risk_factors"):
        st.subheader("Key Risk Factors")
        for factor in risk["key_risk_factors"]:
            st.markdown(f"- {factor}")

    st.subheader("Feasibility Metrics")
    metrics = feasibility.get("assessment_metrics") or {}
    for metric, item in metrics.items():
        item = item or {}
        with st.container(border=True):
            st.markdown(f"**{html.escape(metric.replace('_', ' ').title())}**")
            metric_cols = st.columns([.25, .75])
            with metric_cols[0]:
                st.markdown(f"<div class='va-score-value' style='font-size:1.6rem'>{_score(item.get('score'))}</div>", unsafe_allow_html=True)
            with metric_cols[1]:
                st.markdown(_badge(item.get("status"), STATUS_COLORS.get(item.get("status"), "#6B7280")), unsafe_allow_html=True)
                if item.get("explanation"):
                    st.write(item["explanation"])
                if item.get("missing_information"):
                    st.caption("Missing: " + ", ".join(item["missing_information"]))

    if feasibility.get("aggregation_note"):
        st.caption(feasibility["aggregation_note"])

    st.subheader("SWOT Analysis")
    swot_cols = st.columns(2)
    for index, (key, label, bg, fg) in enumerate(SWOT_BOXES):
        with swot_cols[index % 2]:
            _swot_card(label, swot.get(key), bg, fg)
        if index == 1:
            swot_cols = st.columns(2)

    if prediction.get("explanation"):
        with st.container(border=True):
            st.subheader("Success Prediction")
            st.write(prediction["explanation"])
            st.caption(f"Coverage: {prediction.get('coverage_status', 'unknown')} · Not a calibrated probability")

    missing = result.get("missing_information") or []
    assumptions = result.get("assumptions") or []
    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader("Information Needed")
            for item in missing or ["None identified"]:
                st.markdown(f"- {item}")
    with right:
        with st.container(border=True):
            st.subheader("Assumptions")
            for item in assumptions or ["None identified"]:
                st.markdown(f"- {item}")

    metadata = result.get("assessment_metadata") or {}
    st.caption(
        f"Scoring version: {metadata.get('scoring_version', 'unknown')} · "
        f"Evidence coverage: {metadata.get('evidence_coverage', 'unknown')}"
    )


def page_risk():
    page_header(
        "Risk, SWOT & Feasibility",
        "Generate or load the latest Assessment V2 for a project, with partial evidence shown explicitly.",
    )

    default_id = st.session_state.get("current_project_id") or 1
    project_id = st.number_input("Project ID", min_value=1, step=1, value=int(default_id), key="risk_project_id")
    if st.session_state.get("current_project_name"):
        st.caption(f"Active project: {st.session_state['current_project_name']}")

    generate_col, load_col = st.columns(2)
    generate = generate_col.button("Generate Assessment V2", type="primary", use_container_width=True)
    load_latest = load_col.button("Load latest V2", use_container_width=True)
    if not (generate or load_latest):
        return

    method = "POST" if generate else "GET"
    try:
        with st.spinner("Generating Assessment V2 — this may take a few minutes..." if generate else "Loading Assessment V2..."):
            response = call_api(f"/v2/projects/{int(project_id)}/assessment", method, timeout=120 if generate else 15)
        show_assessment(response)
        if st.button("Open Recommendations & Mitigations"):
            st.session_state["page"] = "Recommendations"
            st.session_state["current_project_id"] = int(project_id)
            st.rerun()
    except HTTPError as error:
        if error.code == 404:
            st.warning("No V2 assessment is saved for this project yet. Generate one first.")
        elif error.code == 409:
            st.warning(f"This project is not ready for Assessment V2: {_detail(error)}")
        elif error.code in (502, 504):
            st.error(f"Assessment V2 could not be generated: {_detail(error)}")
        else:
            st.error(f"Backend error {error.code}: {_detail(error)}")
    except TimeoutError:
        st.error("The request timed out. The project remains saved; try loading the latest assessment later.")
    except URLError:
        st.error("Could not reach the backend.")
    except json.JSONDecodeError:
        st.error("The backend returned an invalid JSON response.")
