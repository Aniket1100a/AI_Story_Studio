from __future__ import annotations

import streamlit as st

from database.models import CATEGORIES, LANGUAGES
from ui.common import badge, get_db
from ui.story_view import render_story


def render() -> None:
    db = get_db()
    st.header("Story Library")
    f1, f2, f3 = st.columns([2, 1, 1])
    search = f1.text_input("Search title or idea")
    language = f2.selectbox("Language", ["All"] + LANGUAGES)
    category = f3.selectbox("Category", ["All"] + CATEGORIES)
    stories = db.list_stories(search, None if language == "All" else language,
                              None if category == "All" else category)
    if not stories:
        st.info("No stories yet. Create one from the Create Story page.")
        return

    labels = {s["id"]: f"#{s['id']} · {s['title'] or s['prompt'][:40]} · "
                       f"{s['language']} · {s['status'].replace('_', ' ')}" for s in stories}
    selected = st.selectbox("Open story", list(labels), format_func=labels.get)
    st.divider()
    render_story(db, selected, key_prefix="lib")

    st.divider()
    with st.expander("Delete this story"):
        st.warning("This permanently removes the story, its scenes and saved files.")
        if st.checkbox("I understand", key=f"del_ok_{selected}") and st.button(
                "Delete story", key=f"del_{selected}"):
            from services import storage_service
            db.delete_story(selected)
            storage_service.delete_story_files(selected)
            st.rerun()
