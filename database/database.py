"""SQLite persistence layer (stdlib sqlite3, one short-lived connection per call)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from config.settings import settings
from database.models import (
    StoryCharacter, StoryRequest, StoryResult, StoryScene,
)

STALE_JOB_MINUTES = 10
_SECRET_HINTS = ("key", "secret", "token", "password")

SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL,
    category TEXT NOT NULL,
    language TEXT NOT NULL,
    duration INTEGER NOT NULL,
    script TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TEXT NOT NULL,
    audience TEXT NOT NULL DEFAULT '',
    story_style TEXT NOT NULL DEFAULT '',
    narration_style TEXT NOT NULL DEFAULT '',
    visual_style TEXT NOT NULL DEFAULT '',
    platforms TEXT NOT NULL DEFAULT '[]',
    fingerprint TEXT NOT NULL DEFAULT '',
    meta TEXT NOT NULL DEFAULT '{}',
    model TEXT NOT NULL DEFAULT '',
    error_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_stories_fp ON stories(fingerprint);

CREATE TABLE IF NOT EXISTS scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    scene_number INTEGER NOT NULL,
    narration TEXT NOT NULL,
    dialogue TEXT NOT NULL DEFAULT '',
    visual_prompt TEXT NOT NULL,
    asset_path TEXT,
    duration REAL NOT NULL,
    characters TEXT NOT NULL DEFAULT '[]',
    environment TEXT NOT NULL DEFAULT '',
    camera_angle TEXT NOT NULL DEFAULT '',
    lighting TEXT NOT NULL DEFAULT '',
    sound_effects TEXT NOT NULL DEFAULT '[]',
    transition TEXT NOT NULL DEFAULT 'cut',
    UNIQUE (story_id, scene_number)
);

CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    character_name TEXT NOT NULL,
    character_description TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    reference_asset TEXT
);

CREATE TABLE IF NOT EXISTS media_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    scene_number INTEGER,
    asset_kind TEXT NOT NULL,
    asset_path TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (story_id, scene_number, asset_kind)
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    video_path TEXT,
    thumbnail_path TEXT,
    duration REAL,
    resolution TEXT,
    quality_status TEXT
);

CREATE TABLE IF NOT EXISTS publishing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    post_id TEXT,
    post_url TEXT,
    status TEXT NOT NULL DEFAULT 'DRAFT',
    scheduled_at TEXT,
    published_at TEXT,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    current_stage TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'RUNNING',
    progress REAL NOT NULL DEFAULT 0,
    error_message TEXT,
    updated_at TEXT NOT NULL
);
"""


class DuplicateJobError(RuntimeError):
    """Raised when a job is already running for the same story."""


def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or settings.db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    # ------------------------------------------------------------------ core
    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def now() -> str:
        return datetime.now(ZoneInfo(settings.timezone)).isoformat(timespec="seconds")

    # --------------------------------------------------------------- stories
    def create_story(self, req: StoryRequest) -> int:
        with self._conn() as c:
            cur = c.execute(
                """INSERT INTO stories (title, prompt, category, language, duration,
                   status, created_at, audience, story_style, narration_style,
                   visual_style, platforms, fingerprint)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (req.title, req.prompt, req.category, req.language, req.duration_seconds,
                 "PENDING", self.now(), req.audience, req.story_style,
                 req.narration_style, req.visual_style, _j(req.platforms),
                 req.fingerprint()),
            )
            return int(cur.lastrowid)

    def find_duplicate(self, req: StoryRequest) -> dict | None:
        with self._conn() as c:
            row = c.execute(
                "SELECT * FROM stories WHERE fingerprint=? AND status!='FAILED' "
                "ORDER BY id DESC LIMIT 1", (req.fingerprint(),)).fetchone()
        return self._story_row(row) if row else None

    @staticmethod
    def _story_row(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["platforms"] = json.loads(d.get("platforms") or "[]")
        d["meta"] = json.loads(d.get("meta") or "{}")
        return d

    def get_story(self, story_id: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM stories WHERE id=?", (story_id,)).fetchone()
        return self._story_row(row) if row else None

    def list_stories(self, search: str = "", language: str | None = None,
                     category: str | None = None, limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM stories WHERE 1=1", []
        if search.strip():
            sql += " AND (title LIKE ? OR prompt LIKE ?)"
            args += [f"%{search.strip()}%"] * 2
        if language:
            sql += " AND language=?"; args.append(language)
        if category:
            sql += " AND category=?"; args.append(category)
        sql += " ORDER BY id DESC LIMIT ?"; args.append(limit)
        with self._conn() as c:
            return [self._story_row(r) for r in c.execute(sql, args).fetchall()]

    def story_request(self, story_id: int) -> StoryRequest:
        s = self.get_story(story_id)
        if not s:
            raise ValueError(f"story {story_id} not found")
        return StoryRequest(
            prompt=s["prompt"], title=s["title"] if s["status"] == "PENDING" else "",
            category=s["category"], language=s["language"], audience=s["audience"],
            duration_seconds=s["duration"], story_style=s["story_style"],
            narration_style=s["narration_style"], visual_style=s["visual_style"],
            platforms=s["platforms"])

    def set_story_status(self, story_id: int, status: str, error: str | None = None) -> None:
        with self._conn() as c:
            c.execute("UPDATE stories SET status=?, error_message=? WHERE id=?",
                      (status, error, story_id))

    def save_generated(self, story_id: int, result: StoryResult, model: str) -> None:
        meta = {
            "hook": result.hook, "ending_twist": result.ending_twist,
            "video_description": result.video_description,
            "hashtags": result.hashtags, "thumbnail_prompt": result.thumbnail_prompt,
        }
        with self._conn() as c:
            c.execute(
                "UPDATE stories SET title=?, script=?, status='SCRIPT_READY', meta=?, "
                "model=?, error_message=NULL WHERE id=?",
                (result.title, result.script, _j(meta), model, story_id))
            c.execute("DELETE FROM scenes WHERE story_id=?", (story_id,))
            c.execute("DELETE FROM characters WHERE story_id=?", (story_id,))
            c.execute("DELETE FROM media_assets WHERE story_id=?", (story_id,))
            for sc in result.scenes:
                self._insert_scene(c, story_id, sc)
            for ch in result.characters:
                c.execute(
                    "INSERT INTO characters (story_id, character_name, "
                    "character_description, role) VALUES (?,?,?,?)",
                    (story_id, ch.name, ch.description, ch.role))

    @staticmethod
    def _insert_scene(c: sqlite3.Connection, story_id: int, sc: StoryScene) -> None:
        c.execute(
            """INSERT INTO scenes (story_id, scene_number, narration, dialogue,
               visual_prompt, duration, characters, environment, camera_angle,
               lighting, sound_effects, transition) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (story_id, sc.scene_number, sc.narration, sc.dialogue, sc.visual_prompt,
             sc.duration_seconds, _j(sc.characters), sc.environment, sc.camera_angle,
             sc.lighting, _j(sc.sound_effects), sc.transition))

    def delete_story(self, story_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM stories WHERE id=?", (story_id,))

    # ---------------------------------------------------------- scenes/chars
    def get_scenes(self, story_id: int) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM scenes WHERE story_id=? ORDER BY scene_number",
                             (story_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["characters"] = json.loads(d["characters"] or "[]")
            d["sound_effects"] = json.loads(d["sound_effects"] or "[]")
            out.append(d)
        return out

    def get_characters(self, story_id: int) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM characters WHERE story_id=? ORDER BY id", (story_id,))]

    def update_scene(self, story_id: int, scene: StoryScene) -> None:
        """Replace one scene. A changed visual prompt invalidates its saved asset."""
        with self._conn() as c:
            old = c.execute("SELECT visual_prompt FROM scenes WHERE story_id=? AND "
                            "scene_number=?", (story_id, scene.scene_number)).fetchone()
            if old is None:
                raise ValueError(f"scene {scene.scene_number} not found in story {story_id}")
            asset_reset = ", asset_path=NULL" if old["visual_prompt"] != scene.visual_prompt else ""
            c.execute(
                f"""UPDATE scenes SET narration=?, dialogue=?, visual_prompt=?, duration=?,
                    characters=?, environment=?, camera_angle=?, lighting=?,
                    sound_effects=?, transition=?{asset_reset}
                    WHERE story_id=? AND scene_number=?""",
                (scene.narration, scene.dialogue, scene.visual_prompt, scene.duration_seconds,
                 _j(scene.characters), scene.environment, scene.camera_angle, scene.lighting,
                 _j(scene.sound_effects), scene.transition, story_id, scene.scene_number))
            narrations = [r["narration"] for r in c.execute(
                "SELECT narration FROM scenes WHERE story_id=? ORDER BY scene_number",
                (story_id,))]
            c.execute("UPDATE stories SET script=? WHERE id=?", ("\n".join(narrations), story_id))
            if old["visual_prompt"] != scene.visual_prompt:
                c.execute(
                    "INSERT INTO media_assets (story_id, scene_number, asset_kind, asset_path, status, error_message) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(story_id, scene_number, asset_kind) "
                    "DO UPDATE SET asset_path=excluded.asset_path, status='PENDING', error_message=NULL",
                    (story_id, scene.scene_number, "image", None, "PENDING", None),
                )

    def load_result(self, story_id: int) -> StoryResult:
        """Rebuild the StoryResult for a saved story (for export / scene regeneration)."""
        story = self.get_story(story_id)
        if not story or not self.get_scenes(story_id):
            raise ValueError(f"story {story_id} has no generated content")
        meta = story["meta"]
        return StoryResult(
            title=story["title"], hook=meta.get("hook", ""),
            characters=[StoryCharacter(name=c["character_name"], role=c["role"],
                                       description=c["character_description"])
                        for c in self.get_characters(story_id)],
            scenes=[StoryScene(
                scene_number=s["scene_number"], duration_seconds=s["duration"],
                narration=s["narration"], dialogue=s["dialogue"], characters=s["characters"],
                environment=s["environment"], camera_angle=s["camera_angle"],
                lighting=s["lighting"], visual_prompt=s["visual_prompt"],
                sound_effects=s["sound_effects"], transition=s["transition"])
                for s in self.get_scenes(story_id)],
            ending_twist=meta.get("ending_twist", ""),
            video_description=meta.get("video_description", ""),
            hashtags=meta.get("hashtags", []),
            thumbnail_prompt=meta.get("thumbnail_prompt", ""))

    # ------------------------------------------------------------------ jobs
    def start_job(self, story_id: int, stage: str) -> int:
        """Create a job; refuse if a non-stale job is already running for the story."""
        cutoff = (datetime.now(ZoneInfo(settings.timezone))
                  - timedelta(minutes=STALE_JOB_MINUTES)).isoformat(timespec="seconds")
        with self._conn() as c:
            c.execute("UPDATE jobs SET status='FAILED', error_message='Interrupted (stale job)' "
                      "WHERE story_id=? AND status='RUNNING' AND updated_at<?",
                      (story_id, cutoff))
            if c.execute("SELECT 1 FROM jobs WHERE story_id=? AND status='RUNNING'",
                         (story_id,)).fetchone():
                raise DuplicateJobError(f"A job is already running for story {story_id}.")
            cur = c.execute("INSERT INTO jobs (story_id, current_stage, status, progress, "
                            "updated_at) VALUES (?,?,'RUNNING',0,?)",
                            (story_id, stage, self.now()))
            return int(cur.lastrowid)

    def update_job(self, job_id: int, *, stage: str | None = None, status: str | None = None,
                   progress: float | None = None, error: str | None = None) -> None:
        sets, args = ["updated_at=?"], [self.now()]
        for col, val in (("current_stage", stage), ("status", status),
                         ("progress", progress), ("error_message", error)):
            if val is not None:
                sets.append(f"{col}=?"); args.append(val)
        args.append(job_id)
        with self._conn() as c:
            c.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", args)

    def recent_jobs(self, limit: int = 10) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT j.*, s.title, s.language FROM jobs j JOIN stories s ON s.id=j.story_id "
                "ORDER BY j.id DESC LIMIT ?", (limit,))]

    # -------------------------------------------------- settings & API usage
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        if any(h in key.lower() for h in _SECRET_HINTS):
            raise ValueError("Secrets must not be stored in the database; use .env instead.")
        with self._conn() as c:
            c.execute("INSERT INTO settings (key, value) VALUES (?,?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def _usage_key(self, service: str) -> str:
        return f"usage:{service}:{datetime.now(ZoneInfo(settings.timezone)).date().isoformat()}"

    def increment_usage(self, service: str) -> int:
        key = self._usage_key(service)
        with self._conn() as c:
            c.execute("INSERT INTO settings (key, value) VALUES (?, '1') "
                      "ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1", (key,))
            return int(c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0])

    def get_usage_today(self, service: str) -> int:
        return int(self.get_setting(self._usage_key(service), "0") or 0)

    # ----------------------------------------------------------------- stats
    def stats(self) -> dict[str, int]:
        q = {
            "stories": "SELECT COUNT(*) FROM stories WHERE status NOT IN ('PENDING','FAILED')",
            "videos": "SELECT COUNT(*) FROM videos WHERE video_path IS NOT NULL",
            "published": "SELECT COUNT(*) FROM publishing WHERE status='PUBLISHED'",
            "pending_approvals": "SELECT COUNT(*) FROM stories WHERE status='WAITING_FOR_APPROVAL'",
            "scheduled": "SELECT COUNT(*) FROM publishing WHERE status='SCHEDULED'",
            "failed_jobs": "SELECT COUNT(*) FROM jobs WHERE status='FAILED'",
        }
        with self._conn() as c:
            return {k: int(c.execute(sql).fetchone()[0]) for k, sql in q.items()}

    def save_character_reference(self, story_id: int, character_name: str,
                                  description: str, role: str = "",
                                  reference_asset: str | None = None) -> None:
        with self._conn() as c:
            existing = c.execute(
                "SELECT id FROM characters WHERE story_id=? AND character_name=?",
                (story_id, character_name),
            ).fetchone()
            if existing:
                c.execute(
                    "UPDATE characters SET character_description=?, role=?, reference_asset=? "
                    "WHERE story_id=? AND character_name=?",
                    (description, role, reference_asset, story_id, character_name),
                )
                return
            c.execute(
                "INSERT INTO characters (story_id, character_name, character_description, role, reference_asset) "
                "VALUES (?,?,?,?,?)",
                (story_id, character_name, description, role, reference_asset),
            )

    def get_media_assets(self, story_id: int) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM media_assets WHERE story_id=? ORDER BY scene_number, asset_kind",
                (story_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_media_asset(self, story_id: int, asset_kind: str, *, scene_number: int | None = None,
                           asset_path: str | None = None, status: str = "READY",
                           error_message: str | None = None) -> dict:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO media_assets (story_id, scene_number, asset_kind, asset_path, status, error_message) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(story_id, scene_number, asset_kind) "
                "DO UPDATE SET asset_path=excluded.asset_path, status=excluded.status, "
                "error_message=excluded.error_message",
                (story_id, scene_number, asset_kind, asset_path, status, error_message),
            )
            return dict(c.execute(
                "SELECT * FROM media_assets WHERE story_id=? AND asset_kind=? AND scene_number IS ?",
                (story_id, asset_kind, scene_number),
            ).fetchone())

    def set_scene_asset(self, story_id: int, scene_number: int, asset_kind: str,
                        asset_path: str | None, *, status: str = "READY",
                        error_message: str | None = None) -> None:
        self.upsert_media_asset(
            story_id, asset_kind,
            scene_number=scene_number,
            asset_path=asset_path,
            status=status,
            error_message=error_message,
        )
        if asset_kind == "image":
            with self._conn() as c:
                c.execute("UPDATE scenes SET asset_path=? WHERE story_id=? AND scene_number=?",
                          (asset_path, story_id, scene_number))

    def get_scene_media(self, story_id: int, scene_number: int, asset_kind: str) -> dict | None:
        with self._conn() as c:
            row = c.execute(
                "SELECT * FROM media_assets WHERE story_id=? AND scene_number=? AND asset_kind=?",
                (story_id, scene_number, asset_kind),
            ).fetchone()
        return dict(row) if row else None
