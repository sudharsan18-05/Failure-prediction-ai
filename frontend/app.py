import streamlit as st

from frontend.utils import call_api, inject_styles
from frontend.views.projects import page_projects
from frontend.views.risk import page_risk
from frontend.views.status import page_status
from frontend.views.submit import page_submit
from frontend.views.strategy import page_strategy

st.set_page_config(
    page_title="VentureAnalyzer",
    page_icon="VA",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_styles()

if "page" not in st.session_state:
    st.session_state["page"] = "My Projects"

NAV_ITEMS = (
    "Submit Project",
    "Risk Assessment",
    "My Projects",
    "System Status",
    "Recommendations",
)


def _sidebar_health():
    online = False
    try:
        online = call_api("/health", timeout=3).get("status") == "ok"
    except Exception:
        online = False
    color = "#22C55E" if online else "#F87171"
    label = "API online" if online else "API offline"
    st.markdown(
        f"<div class='va-status'><span style='background:{color}'></span>{label}</div>",
        unsafe_allow_html=True,
    )


with st.sidebar:
    st.markdown(
        "<div class='va-brand-lockup'><span class='va-mark'>VA</span><span><div class='va-brand'>VentureAnalyzer</div>"
        "<div class='va-brand-sub'>Startup intelligence workspace</div></span></div>"
        "<div class='va-nav-label'>Workspace</div>",
        unsafe_allow_html=True,
    )
    for name in NAV_ITEMS:
        active = st.session_state["page"] == name
        if st.button(
            name,
            key=f"nav_{name}",
            type="primary" if active else "secondary",
            use_container_width=True,
        ):
            st.session_state["page"] = name
            st.rerun()
    st.divider()
    _sidebar_health()

page = st.session_state["page"]
if page == "Submit Project":
    page_submit()
elif page == "Risk Assessment":
    page_risk()
elif page == "My Projects":
    page_projects()
elif page == "Recommendations":
    page_strategy()
else:
    page_status()

st.divider()
st.markdown(
    "<p class='va-footer'>Powered by Gemini</p>",
    unsafe_allow_html=True,
)
