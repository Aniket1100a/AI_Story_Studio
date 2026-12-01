"""Smoke test: every page renders without exceptions (uses a temp DB, no network)."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(_tmp, "ui.db")
os.environ["STORAGE_DIR"] = _tmp
os.environ["GEMINI_API_KEY"] = ""

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from database.database import Database  # noqa: E402
from database.models import StoryRequest  # noqa: E402
from tests.conftest import make_result  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGES = ["Dashboard", "Create Story", "Story Library", "Video Studio", "Publishing Manager",
         "Scheduled Posts", "Analytics", "API Connections", "Settings"]


@pytest.fixture(scope="module")
def seeded():
    db = Database()
    sid = db.create_story(StoryRequest(prompt="seed story idea", language="Hindi"))
    db.save_generated(sid, make_result(), "fake")
    return sid


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, seeded):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"


def test_generate_without_key_shows_clear_error(seeded):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.sidebar.radio[0].set_value("Create Story").run()
    at.text_area[0].set_value("A haunted well that answers wishes").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("GEMINI_API_KEY" in e.value for e in at.error)
