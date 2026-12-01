"""Phase 1 pipeline: script generation + scene planning (one Gemini call).

Later phases add visuals, audio, subtitles, assembly and publishing as further stages.
Failed stages record their error and can be retried without touching other data.
"""
from __future__ import annotations

import logging

from database.database import Database
from database.models import StoryResult
from modules.story_generator import StructuredLLM, generate_story
from services import storage_service

log = logging.getLogger(__name__)


def run_story_generation(db: Database, llm: StructuredLLM, story_id: int) -> StoryResult:
    """Generate (or regenerate) the story for an existing PENDING/FAILED/SCRIPT_READY row."""
    request = db.story_request(story_id)
    job_id = db.start_job(story_id, "GENERATING_SCRIPT")  # raises DuplicateJobError
    db.set_story_status(story_id, "GENERATING_SCRIPT")
    db.update_job(job_id, stage="GENERATING_SCRIPT", progress=0.05)
    try:
        result = generate_story(request, llm)
        db.update_job(job_id, stage="PLANNING_SCENES", progress=0.7)
        db.set_story_status(story_id, "PLANNING_SCENES")
        db.save_generated(story_id, result, llm.model)
        storage_service.save_script_json(story_id, result)
    except Exception as exc:
        log.exception("Story generation failed for story %s", story_id)
        db.set_story_status(story_id, "FAILED", str(exc))
        db.update_job(job_id, status="FAILED", error=str(exc))
        raise
    db.update_job(job_id, status="COMPLETED", progress=1.0)
    return result
