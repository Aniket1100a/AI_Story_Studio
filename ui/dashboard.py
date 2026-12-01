from __future__ import annotations

import streamlit as st

from ui.common import active_model, badge, get_db, gemini_ready


def render() -> None:
    db = get_db()
    st.header("Dashboard")
    s = db.stats()
    r1 = st.columns(4)
    r1[0].metric("Stories generated", s["stories"])
    r1[1].metric("Videos rendered", s["videos"])
    r1[2].metric("Videos published", s["published"])
    r1[3].metric("Pending approvals", s["pending_approvals"])
    r2 = st.columns(4)
    r2[0].metric("Scheduled videos", s["scheduled"])
    r2[1].metric("Failed jobs", s["failed_jobs"])
    r2[2].metric("Connected accounts", 0, help="Social publishing arrives in Phase 4.")
    r2[3].metric("Gemini requests today", db.get_usage_today("gemini"),
                 help="Counted by this app only. It is not the official quota; check "
                      "Google AI Studio for real limits.")

    st.markdown(f"**Gemini:** {badge('Key found' if gemini_ready() else 'No API key', 'ok' if gemini_ready() else 'err')} "
                f"· model `{active_model(db)}`", unsafe_allow_html=True)
    st.caption("Estimated cost tracking arrives in Phase 5. This app currently makes no "
               "paid-only operations; Gemini usage is billed by Google according to your API plan.")

    st.subheader("Recent generation activity")
    jobs = db.recent_jobs(10)
    if not jobs:
        st.info("No jobs yet.")
        return
    st.dataframe(
        [{"Job": j["id"], "Story": j["title"] or f"#{j['story_id']}", "Language": j["language"],
          "Stage": j["current_stage"], "Status": j["status"],
          "Progress": f"{int(j['progress'] * 100)}%", "Updated": j["updated_at"],
          "Error": j["error_message"] or ""} for j in jobs],
        use_container_width=True, hide_index=True)
