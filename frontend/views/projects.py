import json
from datetime import datetime
from urllib.error import HTTPError, URLError

import streamlit as st

from frontend.utils import call_api, page_header, show_analysis


def _date(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d %b %Y")
    except (ValueError, AttributeError):
        return "—"


def page_projects():
    page_header("My Projects", "A focused view of the ventures you have submitted and the intelligence available for each one.")
    try:
        projects = call_api("/projects") or []
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        st.error("We could not load your projects. Check the API connection in System Status and try again.")
        return

    total = len(projects)
    industries = len({p.get("industry") for p in projects if p.get("industry")})
    current = st.session_state.get("current_project_id")
    a, b, c = st.columns(3)
    for col, label, value in ((a, "Submitted projects", total), (b, "Industries represented", industries), (c, "Active workspace", f"#{current}" if current else "None")):
        with col:
            st.markdown(f"<div class='va-stat'><div class='va-stat-label'>{label}</div><div class='va-stat-value'>{value}</div></div>", unsafe_allow_html=True)

    st.write("")
    if not projects:
        st.markdown("<div class='va-empty'><h3>Your workspace is ready</h3><p class='va-muted'>Submit your first project to start building a market and risk intelligence profile.</p></div>", unsafe_allow_html=True)
        if st.button("Submit a project", type="primary"):
            st.session_state["page"] = "Submit Project"
            st.rerun()
        return

    st.markdown("<p class='va-section-label'>Portfolio</p><p class='va-table-note'>Select a project to inspect its latest market analysis.</p>", unsafe_allow_html=True)
    rows = [{"ID": p.get("id"), "Project": p.get("project_name") or "Untitled", "Type": p.get("project_type") or "—", "Industry": p.get("industry") or "—", "Submitted": _date(p.get("created_at", ""))} for p in projects]
    try:
        event = st.dataframe(rows, use_container_width=True, hide_index=True, on_select="rerun", selection_mode="single-row", key="projects_table")
    except TypeError:
        st.dataframe(rows, use_container_width=True, hide_index=True)
        event = None
    picked = list(getattr(getattr(event, "selection", None), "rows", []) or [])
    if picked:
        st.session_state["projects_selected_id"] = int(rows[picked[0]]["ID"])

    default_id = int(st.session_state.get("projects_selected_id") or current or projects[0].get("id"))
    selected_id = st.number_input("Project ID", min_value=1, step=1, value=default_id, key="projects_id_input")
    view_col, retry_col = st.columns([1, 1])
    with view_col:
        view_analysis = st.button("View latest analysis", type="primary", use_container_width=True)
    with retry_col:
        retry_analysis = st.button("Regenerate analysis", use_container_width=True)

    if not (view_analysis or retry_analysis):
        return
    selected_project = next((item for item in projects if item.get("id") == int(selected_id)), {})
    try:
        result = call_api(f"/projects/{int(selected_id)}/market-analysis", "POST" if retry_analysis else "GET", timeout=120 if retry_analysis else 15)
        if result.get("analysis"):
            show_analysis(result["analysis"], project_name=selected_project.get("project_name"), analysis_status=result.get("status", "complete"))
        else:
            st.info("No completed analysis is available for this project yet.")
    except HTTPError as error:
        if error.code == 404:
            st.warning("No saved analysis exists for this project yet. Generate one to continue.")
        elif error.code in (502, 504):
            st.error("The analysis service is temporarily unavailable. The project is saved; try again later.")
        else:
            st.error(f"Could not load the analysis (backend error {error.code}).")
    except TimeoutError:
        st.error("The request timed out. The project is saved; try again later.")
    except (URLError, json.JSONDecodeError, KeyError):
        st.error("Could not reach the analysis service. Check System Status and try again.")
