import streamlit as st

from frontend.utils import API_URL, call_api, page_header


def page_status():
    page_header(
        "System Status",
        "Check whether the API and database are reachable.",
    )
    st.markdown("<div class='va-callout'>These checks use live responses from the configured FastAPI service. A green state confirms the endpoint responded successfully.</div>", unsafe_allow_html=True)
    st.write("")
    columns = st.columns(2)
    for column, (label, path) in zip(columns, [("Backend", "/health"), ("Database", "/health/db")]):
        response = {}
        error_message = None
        try:
            response = call_api(path)
            online = response.get("status") == "ok"
        except Exception as error:
            online = False
            error_message = str(error) or "Request failed"
        color = "#15803D" if online else "#DC2626"
        state = "Online" if online else "Offline"
        with column:
            with st.container(border=True):
                st.caption(label)
                st.markdown(
                    f"<div class='va-score-value' style='font-size:1.6rem;color:{color}'>{state}</div>",
                    unsafe_allow_html=True,
                )
                st.caption(f"{path} · {response.get('status', 'No response') if online else 'Unavailable'}")
                if error_message:
                    st.caption("The service did not return a healthy response.")

    if st.button("Refresh"):
        st.rerun()
    st.caption(f"Backend: {API_URL}")
