"""Integration: `POST /v1/product-content` through the real HTTP stack (User Story 1).

Driven with `httpx.AsyncClient` over `ASGITransport`, which gives a real HTTP round trip through
the real routing, middleware and streaming machinery without opening a socket. That matters
here more than anywhere else in the suite: what is being tested is the sequencing -- pull the
first event, then stream the rest -- and `TestClient` would read the whole body before the
assertions could see the order it arrived in.

The provider is substituted with one `dependency_overrides` entry against
`get_product_content_llm`, which is the single wiring point it exists to be.
"""

import json
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from catalog_ai.api.app import create_app
from catalog_ai.api.dependencies import get_product_content_llm, get_settings
from catalog_ai.domain.product_content import RESULT_EVENT_ORDER, EventName
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import (
    DEFAULT_CHUNKS,
    DEFAULT_LONG_TITLE,
    DEFAULT_SHORT_TITLE,
    FakeProductContentLlm,
)

pytestmark = pytest.mark.anyio

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

ENDPOINT = "/v1/product-content"


@pytest.fixture
def make_app() -> Iterator[Callable[..., FastAPI]]:
    """An app wired to a product-content stand-in, with settings that ignore any `.env`."""

    def _make(llm: FakeProductContentLlm | None = None) -> FastAPI:
        settings = Settings(_env_file=None)
        app = create_app(settings=settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_product_content_llm] = lambda: llm or FakeProductContentLlm()
        return app

    yield _make


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://catalog-ai.test"
    )


def _photo_parts(*photos: bytes) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [
        ("photos", (f"foto-{index}.jpg", data, "image/jpeg")) for index, data in enumerate(photos)
    ]


def _frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse an SSE body into `(event name, data)` pairs, asserting the frame shape as it goes."""
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in body.split("\n\n"):
        if not block:
            continue
        lines = block.split("\n")
        assert len(lines) == 2, f"an event is exactly two lines then a blank one: {block!r}"
        assert lines[0].startswith("event: ")
        assert lines[1].startswith("data: ")
        parsed.append(
            (lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: ")))
        )
    return parsed


async def _collect(response: httpx.Response) -> list[tuple[str, dict[str, Any]]]:
    return _frames(response.text)


async def test_the_route_is_mounted_and_the_existing_routes_are_untouched(
    make_app: Callable[..., FastAPI],
) -> None:
    """Registering the router must not disturb what EDI-157 and EDI-158 already delivered."""
    app = make_app()

    # Read through the published schema rather than the route objects: the schema is what a
    # consumer sees, and FastAPI is free to change how it stores an included router.
    paths = set(app.openapi()["paths"])
    assert ENDPOINT in paths
    assert "/health" in paths

    async with _client(app) as client:
        health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"


async def test_a_photo_and_a_note_stream_the_five_results_in_order(
    make_app: Callable[..., FastAPI],
) -> None:
    fake = FakeProductContentLlm()

    async with _client(make_app(fake)) as client:
        response = await client.post(
            ENDPOINT,
            files=_photo_parts(JPEG),
            data={"note": "Suporte de headset impresso em 3D, preto fosco."},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    # So a proxy cannot buffer the stream into one lump and defeat the point of streaming.
    assert response.headers["x-accel-buffering"] == "no"

    frames = await _collect(response)
    names = [name for name, _ in frames]
    collapsed = [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]
    assert collapsed == [event.value for event in RESULT_EVENT_ORDER]
    assert names[-1] == EventName.DONE.value

    payloads = dict(frames)

    # The agreed field names, exactly -- this is what the storefront's parser reads.
    assert set(payloads[EventName.TITLES.value]) == {"short", "long"}
    assert payloads[EventName.TITLES.value]["short"] == DEFAULT_SHORT_TITLE
    assert payloads[EventName.TITLES.value]["long"] == DEFAULT_LONG_TITLE

    assert set(payloads[EventName.DIMENSIONS.value]) == {
        "length_cm",
        "width_cm",
        "height_cm",
        "source",
    }
    assert payloads[EventName.DIMENSIONS.value]["source"] == "unknown"
    # A measurement that is unknown is sent as null, not omitted: a missing key and a null one
    # are different things to a typed parser.
    assert payloads[EventName.DIMENSIONS.value]["length_cm"] is None

    assert set(payloads[EventName.OBJECTIONS.value]) == {"items"}
    assert len(payloads[EventName.OBJECTIONS.value]["items"]) == 3
    for item in payloads[EventName.OBJECTIONS.value]["items"]:
        assert set(item) == {"objection", "answer"}
        assert item["objection"] and item["answer"]

    assert payloads[EventName.DONE.value] == {}

    chunks = [data["chunk"] for name, data in frames if name == EventName.DESCRIPTION.value]
    assert "".join(chunks) == "".join(DEFAULT_CHUNKS)

    # The note reached the provider; the photos reached both calls.
    assert fake.notes == ["Suporte de headset impresso em 3D, preto fosco."] * 2
    assert [len(batch) for batch in fake.photo_batches] == [1, 1]


async def test_five_photos_reach_the_provider_in_the_order_they_were_sent(
    make_app: Callable[..., FastAPI],
) -> None:
    """FR-007: a note that says "a segunda foto" has to mean the second part of the request."""
    photos = [JPEG + bytes([index]) for index in range(5)]
    fake = FakeProductContentLlm()

    async with _client(make_app(fake)) as client:
        response = await client.post(
            ENDPOINT,
            files=_photo_parts(*photos),
            data={"note": "A segunda foto tem uma trena do lado."},
        )

    assert response.status_code == 200
    for batch in fake.photo_batches:
        assert [photo.data for photo in batch] == photos
        assert [photo.index for photo in batch] == [0, 1, 2, 3, 4]


async def test_a_request_with_no_note_sends_an_empty_note_to_the_provider(
    make_app: Callable[..., FastAPI],
) -> None:
    fake = FakeProductContentLlm()

    async with _client(make_app(fake)) as client:
        response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

    assert response.status_code == 200
    assert fake.notes == ["", ""]
    assert [name for name, _ in await _collect(response)][-1] == EventName.DONE.value


async def test_a_png_is_accepted_on_its_bytes_whatever_the_part_claimed(
    make_app: Callable[..., FastAPI],
) -> None:
    """The declared type here is `image/jpeg` for a part whose bytes are PNG -- see the
    `unsupported_format` case, which is User Story 3. This one sends PNG honestly."""
    async with _client(make_app()) as client:
        response = await client.post(ENDPOINT, files=[("photos", ("foto.png", PNG, "image/png"))])

    assert response.status_code == 200


async def test_the_titles_arrive_before_the_description_has_finished(
    make_app: Callable[..., FastAPI],
) -> None:
    """The contract's whole reason for streaming: the panel fills as the text is written.

    Asserted by reading the response as it arrives rather than after it has closed -- the
    provider stand-in is still producing chunks when the titles frame has already been read.
    """
    fake = FakeProductContentLlm()

    async with (
        _client(make_app(fake)) as client,
        client.stream("POST", ENDPOINT, files=_photo_parts(JPEG)) as response,
    ):
        assert response.status_code == 200
        first = await _first_frame(response.aiter_text())

    assert first.startswith(f"event: {EventName.TITLES.value}\n")


async def _first_frame(chunks: AsyncIterator[str]) -> str:
    """Read only as far as the first complete event, then stop reading."""
    buffered = ""
    async for chunk in chunks:
        buffered += chunk
        if "\n\n" in buffered:
            return buffered.split("\n\n")[0] + "\n\n"
    raise AssertionError(f"the stream closed before one complete event arrived: {buffered!r}")
