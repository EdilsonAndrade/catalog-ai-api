"""The one test that generates real images. Opt-in, and it costs real money.

About **12 cents** a run at the time of writing: three images at roughly $0.039 each. That
price is why this is one test and not a suite, and why it asks for the default three rather
than the maximum nine.

Principle III asks for evaluations against a live model to run as a separate step, and
`tests/live/conftest.py` is that step: nothing here runs without `RUN_LIVE_TESTS=1`. A bare
`uv run pytest` reports it skipped and contacts nobody.

What it proves is the half no stand-in can: that the real image model, given a real photograph
and this feature's real prompt, answers with bytes that survive the pipeline and satisfy every
promise the contract makes about a delivered image. Everything about the *orchestration* --
the counts, the retry, the budget, the measurement rule -- is already covered without a
provider in tests/integration/test_generate_product_images.py.

What it deliberately does **not** assert is whether the product looks right. No automated check
can judge "same colour, same shape, same layer lines"; that is a person's job, and it is step 5
of quickstart.md. This test covers the mechanical promises, and says so rather than implying
the fidelity question is settled.
"""

import os
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

from catalog_ai.api.app import create_app
from catalog_ai.api.dependencies import get_settings
from catalog_ai.domain.product_image import (
    DEFAULT_SCENE_IMAGES,
    MAX_IMAGE_BYTES,
    OUTPUT_EDGE_PX,
    image_budget_seconds,
)
from catalog_ai.infrastructure.settings import Settings

pytestmark = pytest.mark.anyio

ENDPOINT = "/v1/product-content"

PHOTO_ENV_VAR = "LIVE_TEST_PHOTO"
DEFAULT_PHOTO = Path(__file__).resolve().parent / "photos" / "frente.jpg"
"""The same photograph the text live test uses, and not committed, for the same reasons."""

NOTE = "Suporte de headset preto fosco, impresso em 3D."
"""Describes the product and asks for nothing of the scene.

Deliberately states no size: a measurement image would be a fourth billed image, and the rule
that produces it is already proven without a provider.
"""


@pytest.fixture
def photo() -> bytes:
    configured = os.getenv(PHOTO_ENV_VAR)
    path = Path(configured) if configured else DEFAULT_PHOTO

    if not path.is_file():
        pytest.skip(
            f"No photograph to send. Put a JPEG at {DEFAULT_PHOTO} or set "
            f"{PHOTO_ENV_VAR} to one (quickstart.md step 3)."
        )

    data = path.read_bytes()
    assert data, f"{path} is empty"
    return data


@pytest.fixture
def live_client() -> Iterator[httpx.AsyncClient]:
    """A client over the app wired to the **real** adapters, with no override at all."""
    settings = Settings()
    if not settings.image_provider_configured:
        pytest.skip("GEMINI_API_KEY is not configured, so there is nothing live to test.")
    if not settings.anthropic_api_key_configured:
        pytest.skip("ANTHROPIC_API_KEY is not configured; the run needs the text half too.")

    app = create_app(settings=settings)
    app.dependency_overrides[get_settings] = lambda: settings

    yield httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://catalog-ai.live",
        # Must outlast the run's own ceiling, or it would be the client that gave up and the
        # test would blame the provider for the client's impatience.
        timeout=image_budget_seconds(DEFAULT_SCENE_IMAGES) + 60,
    )


async def test_a_real_run_delivers_images_that_keep_every_mechanical_promise(
    live_client: httpx.AsyncClient, photo: bytes
) -> None:
    """One real three-image run: the shape, the format and the byte ceiling.

    Costs about 12 cents. Each assertion is made against the bytes that actually came down the
    wire, decoded here -- not against the event's own description of them, which is exactly the
    thing that could be wrong.
    """
    import base64
    import json

    async with live_client as client:
        response = await client.post(
            ENDPOINT,
            files=[("photos", ("frente.jpg", photo, "image/jpeg"))],
            data={"note": NOTE, "generate_images": "true"},
        )

    assert response.status_code == 200, response.text

    images: list[dict[str, object]] = []
    summary: dict[str, object] | None = None
    for block in response.text.split("\n\n"):
        if not block:
            continue
        name, data = block.split("\n")
        payload = json.loads(data.removeprefix("data: "))
        if name == "event: image":
            images.append(payload)
        elif name == "event: image_summary":
            summary = payload

    assert summary is not None, "a run that asked for images must say what it delivered"
    assert summary["requested"] == DEFAULT_SCENE_IMAGES
    assert len(images) == summary["delivered"]
    assert len(images) >= 1, "not one image survived; see the log for the provider's reason"

    positions = sorted(int(str(image["position"])) for image in images)
    assert len(set(positions)) == len(positions), "two images claimed the same position"

    for image in images:
        assert image["media_type"] == "image/jpeg"
        raw = base64.b64decode(str(image["data_base64"]), validate=True)

        assert len(raw) <= MAX_IMAGE_BYTES, (
            f"a delivered image is {len(raw)} bytes, over the {MAX_IMAGE_BYTES} ceiling"
        )
        with Image.open(BytesIO(raw)) as decoded:
            decoded.load()
            assert decoded.format == "JPEG"
            assert decoded.size == (OUTPUT_EDGE_PX, OUTPUT_EDGE_PX)

    # Whether the *product* is faithful is a person's judgement, and quickstart.md step 5 is
    # where it is made. Nothing here should be read as having settled that question.
