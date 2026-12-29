"""The one test that talks to the real Claude API. Opt-in, and it costs real money.

Principle III asks for evaluations against a live model to run as a separate step from the
suite, and this directory is that step: `tests/live/conftest.py` skips everything here unless
`RUN_LIVE_TESTS=1`. A bare `uv run pytest` reports it skipped and contacts nothing.

What it proves is the half no stand-in can: that a real model, given a real photograph and this
feature's real prompts and tool schema, answers in a shape the contract accepts. Everything
about the *orchestration* is already covered without a provider -- see
tests/unit/test_generate_product_content.py and
tests/integration/test_product_content_endpoint.py. This one is about the prompts and the tool.

The assertions are therefore deliberately about shape and range, never about wording. A model
is free to call the same product by a different name on two runs; it is not free to return four
measurements, two objections, or a title that breaks Mercado Livre's limit.
"""

import json
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from catalog_ai.api.app import create_app
from catalog_ai.api.dependencies import get_settings
from catalog_ai.domain.product_content import (
    LONG_TITLE_LIMIT,
    MAX_OBJECTIONS,
    MIN_OBJECTIONS,
    RESULT_EVENT_ORDER,
    SHORT_TITLE_LIMIT,
    DimensionSource,
    EventName,
)
from catalog_ai.infrastructure.settings import Settings

pytestmark = pytest.mark.anyio

ENDPOINT = "/v1/product-content"

PHOTO_ENV_VAR = "LIVE_TEST_PHOTO"
"""Path to the photograph to send. Overrides the default below."""

DEFAULT_PHOTO = Path(__file__).resolve().parent / "photos" / "frente.jpg"
"""Where the test looks when `LIVE_TEST_PHOTO` is unset.

Not committed: a photograph is binary, belongs to whoever took it, and would be dead weight in
every clone. Put one there, or point the variable at one -- quickstart.md step 3 says which.
"""

NOTE = "Mede 20 x 15 x 10 cm."
"""A note that states the size, so `source` has a definite right answer: `prompt`.

Sending no note would leave the model free to answer `unknown` or `photo_estimate` depending on
what is in shot, and a test that accepts either proves nothing about the rule.
"""


@pytest.fixture
def photo() -> bytes:
    """The photograph to send, or a skip that says how to provide one."""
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
    """A client over the app wired to the **real** adapter, with no override at all.

    `Settings()` reads the developer's own `.env`, which is the point: the credential and the
    model under test are the ones the service would actually use.
    """
    settings = Settings()
    if not settings.anthropic_api_key_configured:
        pytest.skip("ANTHROPIC_API_KEY is not configured, so there is nothing live to test.")

    app = create_app(settings=settings)
    app.dependency_overrides[get_settings] = lambda: settings

    yield httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://catalog-ai.live",
        # The run's own ceiling is TOTAL_RUN_TIMEOUT_SECONDS; the client must outlast it, or
        # it would be the client that gave up and the test would blame the wrong thing.
        timeout=180,
    )


async def _frames(response: httpx.Response) -> list[tuple[str, dict[str, Any]]]:
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in response.text.split("\n\n"):
        if not block:
            continue
        lines = block.split("\n")
        assert len(lines) == 2, f"an event is exactly two lines then a blank one: {block!r}"
        parsed.append(
            (lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: ")))
        )
    return parsed


async def test_a_real_photo_through_the_real_api_answers_within_the_contract(
    live_client: httpx.AsyncClient, photo: bytes
) -> None:
    """One real run, asserted on shape and range alone."""
    async with live_client as client:
        response = await client.post(
            ENDPOINT,
            files=[("photos", ("frente.jpg", photo, "image/jpeg"))],
            data={"note": NOTE},
        )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")

    frames = await _frames(response)
    names = [name for name, _ in frames]

    assert EventName.ERROR.value not in names, f"the run failed: {frames[-1] if frames else None}"

    collapsed = [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]
    assert collapsed == [event.value for event in RESULT_EVENT_ORDER]
    assert names[-1] == EventName.DONE.value

    payloads = dict(frames)

    # Both titles are within their marketplace limits, and neither is empty.
    titles = payloads[EventName.TITLES.value]
    assert 0 < len(titles["short"]) <= SHORT_TITLE_LIMIT, titles["short"]
    assert 0 < len(titles["long"]) <= LONG_TITLE_LIMIT, titles["long"]

    # Three to five objections, each a question with an answer.
    items = payloads[EventName.OBJECTIONS.value]["items"]
    assert MIN_OBJECTIONS <= len(items) <= MAX_OBJECTIONS, len(items)
    for item in items:
        assert item["objection"].strip()
        assert item["answer"].strip()

    # The source is one of the three, and the note stated the size, so it should be `prompt`.
    dimensions = payloads[EventName.DIMENSIONS.value]
    assert dimensions["source"] in {source.value for source in DimensionSource}
    assert dimensions["source"] == DimensionSource.PROMPT.value, (
        "the note stated the size, so the measurement is the seller's fact and not an estimate"
    )
    for measurement in ("length_cm", "width_cm", "height_cm"):
        assert dimensions[measurement] is not None

    # The description arrived in pieces and joins into prose, not into a field list.
    chunks = [data["chunk"] for name, data in frames if name == EventName.DESCRIPTION.value]
    assert chunks, "the description was never streamed"
    description = "".join(chunks).strip()
    assert len(description) > 80, description
    assert "Descrição:" not in description, "the prompt forbids field labels in the prose"


async def test_the_titles_arrive_before_the_description_has_finished(
    live_client: httpx.AsyncClient, photo: bytes
) -> None:
    """FR-004 against a real model: the panel can show the titles while the prose is written.

    A stand-in can be made to behave this way; only a real run proves that the two-call design
    actually buys the seller the wait it was meant to.
    """
    async with (
        live_client as client,
        client.stream(
            "POST",
            ENDPOINT,
            files=[("photos", ("frente.jpg", photo, "image/jpeg"))],
            data={"note": NOTE},
        ) as response,
    ):
        assert response.status_code == 200
        first = await _first_frame(response.aiter_text())

    assert first.startswith(f"event: {EventName.TITLES.value}\n"), first


async def _first_frame(chunks: AsyncIterator[str]) -> str:
    """Read only as far as the first complete event, then stop reading."""
    buffered = ""
    async for chunk in chunks:
        buffered += chunk
        if "\n\n" in buffered:
            return buffered.split("\n\n")[0] + "\n\n"
    raise AssertionError(f"the stream closed before one complete event arrived: {buffered!r}")
