import pytest

from database.database import Database
from database.models import StoryCharacter, StoryRequest, StoryResult, StoryScene


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "test.db")


@pytest.fixture
def request_obj():
    return StoryRequest(prompt="A lighthouse keeper hears a knock from the sea",
                        category="Horror", language="Hindi", duration_seconds=30)


def make_result(n: int = 4) -> StoryResult:
    return StoryResult(
        title="Lighthouse", hook="Knock, knock.",
        characters=[StoryCharacter(name="Ravi", role="lead",
                                   description="45yo man, grey beard, yellow raincoat")],
        scenes=[StoryScene(scene_number=99, duration_seconds=7.5, narration=f"Line {i}",
                           characters=["Ravi"], visual_prompt=f"Ravi in a lighthouse {i}")
                for i in range(n)],
        ending_twist="He was the ghost.", video_description="desc",
        hashtags=["horror", "#Story Time", "horror"], thumbnail_prompt="dark tower")


class FakeLLM:
    """Stands in for GeminiService; returns canned objects, records prompts."""
    model = "fake-model"

    def __init__(self):
        self.prompts = []

    def generate_structured(self, prompt, schema, system_instruction=None):
        self.prompts.append(prompt)
        if schema is StoryResult:
            return make_result()
        return StoryScene(scene_number=1, duration_seconds=7, narration="New line",
                          visual_prompt="new prompt")
