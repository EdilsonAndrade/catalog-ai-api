"""The model's instructions, read from versioned files rather than written in logic.

Principle III: "versioned prompt files, never strings in logic". The version lives in the
filename, so changing what the model is told produces a new file and a diff a reviewer can read,
instead of a quoted string edited in place inside a function.

This lives in `infrastructure` because reading a file is reaching outside the process, and because
the guard in tests/unit/test_architecture.py forbids `pathlib` in `domain` and `application` --
the rule doing its job rather than an inconvenience to route around.
"""

from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"
"""`src/catalog_ai/infrastructure/prompts.py` -> repository root -> `prompts/`.

Resolved from this file rather than from the working directory, so the service finds its prompts
whether it was started by `make dev`, by uvicorn from another directory, or by pytest.
"""

FACTS_PROMPT = "product_content_facts.pt-BR.v1"
"""First call: titles, dimensions and objections, as one strict tool call."""

DESCRIPTION_PROMPT = "product_content_description.pt-BR.v1"
"""Second call: the description, streamed."""

SCENE_IMAGE_PROMPT = "product_image_scene.pt-BR.v1"
"""EDI-160: one scene image -- the real product, a changed environment."""

MEASURE_IMAGE_PROMPT = "product_image_measure.pt-BR.v1"
"""EDI-160: the clean photograph the dimension lines are drawn over.

Separate from the scene prompt because what it forbids is different: this one must contain no
ruler, no object placed for scale and no text, since the figures are drawn afterwards from the
measurements actually established (FR-042).
"""


class PromptNotFound(RuntimeError):
    """A prompt file is missing or empty.

    Raised rather than falling back to a default instruction or to an empty string. An empty
    system instruction does not fail: the model answers anyway, confidently, ignoring every rule
    the file was carrying -- which is a far more expensive failure than a startup error.
    """


@lru_cache
def load_prompt(name: str) -> str:
    """Return the text of `prompts/<name>.md`, read once per process.

    Cached because both calls of every run need a prompt and the files never change while the
    process runs. `lru_cache` does not cache exceptions, so a file added after a failed read is
    picked up on the next call.

    Raises:
        PromptNotFound: the file does not exist, or holds nothing but whitespace.
    """
    path = PROMPTS_DIR / f"{name}.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PromptNotFound(f"Prompt file not found: {path}") from exc

    if not text.strip():
        raise PromptNotFound(f"Prompt file is empty: {path}")
    return text
