import html
import json
from urllib.error import HTTPError, URLError

import streamlit as st

from frontend.utils import call_api, count_chart, page_header, score_card

# Endpoints from the Swagger page (Milestone 2).
# COMBINED_PATH matches routers/assessments.py. Set it to None to use the three separate endpoints below.
COMBINED_PATH = "/projects/{id}/assessment"
RISK_PATH = "/api/projects/{id}/risk-assessment"
SWOT_PATH = "/api/projects/{id}/swot"
FEASIBILITY_PATH = "/api/projects/{id}/feasibility"

LEVEL_COLORS = {"low": "#15803D", "medium": "#D97706", "high": "#DC2626", "unknown": "#6B7280"}
VERDICT_LABELS = {
    "feasible": ("Feasible", "#15803D"),
    "feasible_with_conditions": ("Feasible with conditions", "#D97706"),
    "not_feasible": ("Not feasible", "#DC2626"),
    "insufficient_information": ("Insufficient information", "#6B7280"),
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


def _call(path, method, project_id):
    return call_api(path.format(id=project_id), method)


def _normalize(risk, swot, feas, combined=None):
    """Return the AssessmentResult shape from schemas.py."""
    if combined is not None:
        return combined.get("result", combined)
    return {
        "risk": risk or {},
        "swot": swot or {},
        "feasibility": feas or {},
        "missing_information": (risk or {}).get("missing_information", [])
        + (feas or {}).get("missing_information", []),
        "assumptions": (risk or {}).get("assumptions", []) + (feas or {}).get("assumptions", []),
    }


def _fetch(project_id, method):
    """method is 'POST' (generate) or 'GET' (latest)."""
    if COMBINED_PATH:
        response = _call(COMBINED_PATH, method, project_id)
        if method == "POST" and not (isinstance(response, dict) and "result" in response):
            response = _call(COMBINED_PATH, "GET", project_id)
        return _normalize(None, None, None, response)
    return _normalize(
        _call(RISK_PATH, method, project_id),
        _call(SWOT_PATH, method, project_id),
        _call(FEASIBILITY_PATH, method, project_id),
    )


def _card(title, body_html, bg="#F8FAFC", fg="#1B2430"):
    st.markdown(
        f"<div class='va-swot' style='background:{bg};color:{fg}'>"
        f"<div class='va-swot-title'>{html.escape(title)}</div>"
        f"<ul>{body_html}</ul></div>",
        unsafe_allow_html=True,
    )


def _items(values):
    values = values or []
    if not values:
        return "<li>No data</li>"
    return "".join(f"<li>{html.escape(str(value))}</li>" for value in values)


def show_assessment(result: dict):
    risk = result.get("risk", {}) or {}
    swot = result.get("swot", {}) or {}
    feas = result.get("feasibility", {}) or {}

    score = risk.get("score")
    level = (risk.get("level") or "unknown").lower()
    color = LEVEL_COLORS.get(level, LEVEL_COLORS["unknown"])
    verdict_label, verdict_color = VERDICT_LABELS.get(
        feas.get("verdict"), ("Not available", "#6B7280")
    )
    fscore = feas.get("score")

    st.markdown("<p class='va-section-label'>Decision overview</p>", unsafe_allow_html=True)
    risk_col, feas_col = st.columns(2)
    with risk_col:
        score_text = "N/A" if score is None else f"{score:.0f}"
        score_card("Overall Risk Score", score_text, f"{level.upper()} RISK", color)
        if score is not None:
            st.progress(min(max(score / 100, 0.0), 1.0))
    with feas_col:
        score_card(
            "Feasibility Score",
            "N/A" if fscore is None else f"{fscore:.0f}%",
            verdict_label,
            verdict_color,
        )
        if fscore is not None:
            st.progress(min(max(fscore / 100, 0.0), 1.0))

    st.subheader("Risk Assessment")
    if level == "unknown":
        st.info("A risk level was not returned for this assessment. Review the factors below before making a decision.")
    if risk.get("explanation"):
        st.write(risk["explanation"])
    st.markdown("**Key risk factors**")
    for factor in risk.get("factors", []) or ["No risk factors returned"]:
        st.markdown(f"- {factor}")

    st.subheader("SWOT Analysis")
    row1 = st.columns(2)
    row2 = st.columns(2)
    for (key, label, bg, fg), col in zip(SWOT_BOXES, row1 + row2):
        with col:
            _card(label, _items(swot.get(key)), bg, fg)
            st.write("")
    count_chart(
        "SWOT coverage",
        ["Strengths", "Weaknesses", "Opportunities", "Threats"],
        [
            len(swot.get("strengths") or []),
            len(swot.get("weaknesses") or []),
            len(swot.get("opportunities") or []),
            len(swot.get("threats") or []),
        ],
    )

    st.subheader("Project Feasibility")
    if feas.get("explanation"):
        st.write(feas["explanation"])
    st.markdown("**Constraints**")
    for constraint in feas.get("constraints", []) or ["No constraints returned"]:
        st.markdown(f"- {constraint}")

    left, right = st.columns(2)
    with left:
        with st.expander("Missing information", expanded=bool(result.get("missing_information"))):
            for item in result.get("missing_information", []) or ["None"]:
                st.markdown(f"- {item}")
    with right:
        with st.expander("Assumptions"):
            for item in result.get("assumptions", []) or ["None"]:
                st.markdown(f"- {item}")


def page_risk():
    page_header(
        "Risk, SWOT & Feasibility",
        "Generate a new assessment or load the latest saved result for a project.",
    )

    default_id = st.session_state.get("current_project_id") or 1
    project_id = st.number_input("Project ID", min_value=1, step=1, value=int(default_id))
    if st.session_state.get("current_project_name"):
        st.caption(f"Last submitted: {st.session_state['current_project_name']}")

    col_a, col_b = st.columns(2)
    generate = col_a.button("Generate assessment", type="primary")
    load_latest = col_b.button("Load latest saved")
    if not (generate or load_latest):
        return

    method = "POST" if generate else "GET"
    spinner_text = "Generating assessment — this may take a few minutes..." if generate else "Loading..."
    try:
        with st.spinner(spinner_text):
            result = _fetch(int(project_id), method)
    except HTTPError as error:
        if error.code == 404 and not generate:
            st.warning("No saved assessment for this project yet. Click Generate assessment.")
        elif error.code == 501:
            st.warning(
                "Assessment generation is not available yet. "
                f"{_detail(error)} "
                "You can load a previously saved assessment if one exists."
            )
        else:
            st.error(f"Backend error {error.code}: {_detail(error)}")
        return
    except TimeoutError:
        st.error("The request timed out. The backend may still be processing; try Load latest saved.")
        return
    except URLError:
        st.error("Could not reach the backend.")
        return
    except json.JSONDecodeError:
        st.error("The backend returned an invalid JSON response.")
        return

    show_assessment(result)
