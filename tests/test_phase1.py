import pytest
from pydantic import ValidationError

from automation.pipeline import run_story_generation
from database.database import DuplicateJobError
from database.models import StoryResult, StoryScene, VISUAL_STYLES
from modules.story_generator import build_story_prompt, regenerate_scene
from services.gemini_service import _strip_fences
from tests.conftest import FakeLLM, make_result


def test_scenes_renumbered_and_script_derived():
    r = make_result(3)
    assert [s.scene_number for s in r.scenes] == [1, 2, 3]
    assert r.script == "Line 0\nLine 1\nLine 2"


def test_hashtags_normalised_and_deduped():
    assert make_result().hashtags == ["#horror", "#StoryTime"]


def test_empty_scenes_rejected():
    with pytest.raises(ValidationError):
        StoryResult(title="t", hook="h", scenes=[])


def test_blank_narration_rejected():
    with pytest.raises(ValidationError):
        StoryScene(narration="  ", visual_prompt="x")


def test_duration_warning():
    r = make_result(4)  # 30s total
    assert r.duration_warning(30) is None
    assert r.duration_warning(90) is not None


def test_prompt_contains_requirements(request_obj):
    p = build_story_prompt(request_obj)
    assert "Devanagari" in p and "30 seconds" in p and "Horror" in p


def test_strip_fences():
    assert _strip_fences('```json\n{"a": 1}\n```') == '{"a": 1}'


def test_fingerprint_ignores_case_and_spacing(request_obj):
    other = request_obj.model_copy(update={"prompt": "  a LIGHTHOUSE keeper  hears a knock from the sea "})
    assert other.fingerprint() == request_obj.fingerprint()


def test_pipeline_saves_story(db, request_obj, tmp_path, monkeypatch):
    monkeypatch.setattr("services.storage_service.settings",
                        type("S", (), {"storage_dir": tmp_path})())
    sid = db.create_story(request_obj)
    run_story_generation(db, FakeLLM(), sid)
    story = db.get_story(sid)
    assert story["status"] == "SCRIPT_READY" and story["title"] == "Lighthouse"
    assert len(db.get_scenes(sid)) == 4 and len(db.get_characters(sid)) == 1
    assert (tmp_path / "scripts" / f"story_{sid}" / "story.json").exists()
    assert db.stats()["stories"] == 1
    assert db.load_result(sid).title == "Lighthouse"


def test_failed_generation_recorded_and_retryable(db, request_obj):
    class Boom(FakeLLM):
        def generate_structured(self, *a, **k):
            raise RuntimeError("quota")
    sid = db.create_story(request_obj)
    with pytest.raises(RuntimeError):
        run_story_generation(db, Boom(), sid)
    assert db.get_story(sid)["status"] == "FAILED"
    assert db.stats()["failed_jobs"] == 1
    run_story_generation(db, FakeLLM(), sid)  # retry works
    assert db.get_story(sid)["status"] == "SCRIPT_READY"


def test_duplicate_running_job_blocked(db, request_obj):
    sid = db.create_story(request_obj)
    db.start_job(sid, "GENERATING_SCRIPT")
    with pytest.raises(DuplicateJobError):
        db.start_job(sid, "GENERATING_SCRIPT")


def test_duplicate_request_detected(db, request_obj):
    assert db.find_duplicate(request_obj) is None
    db.create_story(request_obj)
    assert db.find_duplicate(request_obj) is not None


def test_scene_regeneration_updates_script(db, request_obj):
    sid = db.create_story(request_obj)
    db.save_generated(sid, make_result(), "m")
    llm = FakeLLM()
    scene = regenerate_scene(request_obj, db.load_result(sid), 2, llm, "make it scarier")
    assert "make it scarier" in llm.prompts[0]
    db.update_scene(sid, scene)
    assert db.get_scenes(sid)[1]["narration"] == "New line"
    assert "New line" in db.get_story(sid)["script"]


def test_secrets_refused_in_settings_table(db):
    with pytest.raises(ValueError):
        db.set_setting("gemini_api_key", "abc")
    db.set_setting("gemini_model", "x")
    assert db.get_setting("gemini_model") == "x"


def test_usage_counter(db):
    assert db.get_usage_today("gemini") == 0
    db.increment_usage("gemini"); db.increment_usage("gemini")
    assert db.get_usage_today("gemini") == 2


def test_delete_cascades(db, request_obj):
    sid = db.create_story(request_obj)
    db.save_generated(sid, make_result(), "m")
    db.delete_story(sid)
    assert db.get_scenes(sid) == [] and db.get_characters(sid) == []


def test_hashtags_split_when_model_returns_one_joined_string():
    r = make_result()
    r2 = StoryResult(title="t", hook="h", scenes=r.scenes,
                     hashtags=["#रहस्य #Horror #Hindi Reels, #Viral"])
    assert r2.hashtags == ["#रहस्य", "#Horror", "#HindiReels", "#Viral"]


def test_2d_stickman_flat_vector_style_is_available(request_obj):
    assert "2D Stickman Flat Vector" in VISUAL_STYLES
    req = request_obj.model_copy(update={"visual_style": "2D Stickman Flat Vector"})
    prompt = build_story_prompt(req)
    assert "clean 2D stickman characters" in prompt
    assert "flat-vector illustration" in prompt
