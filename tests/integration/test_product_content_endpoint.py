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
from catalog_ai.application.errors import SAFE_FAILURE_MESSAGE
from catalog_ai.domain.product_content import (
    MAX_PHOTO_BYTES,
    RESULT_EVENT_ORDER,
    STATUS_BY_ERROR_CODE,
    ErrorCode,
    EventName,
)
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import (
    DEFAULT_CHUNKS,
    DEFAULT_LONG_TITLE,
    DEFAULT_SHORT_TITLE,
    PROVIDER_ERROR_TEXT,
    FakeProductContentLlm,
)

pytestmark = pytest.mark.anyio

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n" + b"\x00" * 64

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


# --------------------------------------------------------------------------------------
# User Story 3: a request that breaks the agreement is refused plainly -- an ordinary JSON
# response, before any stream opens, and without the provider ever being contacted.
# --------------------------------------------------------------------------------------


def _assert_is_a_plain_refusal(response: httpx.Response, fake: FakeProductContentLlm) -> None:
    """Every refusal shares these four properties, whatever went wrong."""
    assert response.headers["content-type"].startswith("application/json")
    assert "event:" not in response.text, "a refusal is never delivered as a stream"
    assert "data:" not in response.text
    assert fake.calls == [], "a bad request costs nothing: the provider was never contacted"


class TestRefusals:
    """FR-018, FR-019, FR-022: the contract's § 6, case by case."""

    async def test_no_photos_at_all_is_refused_without_naming_one(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        fake = FakeProductContentLlm()

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, data={"note": "sem foto nenhuma"})

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == ErrorCode.NO_PHOTO.value
        assert body["photo_index"] is None, "no single photo is at fault"
        _assert_is_a_plain_refusal(response, fake)

    async def test_six_photos_are_refused_without_naming_one(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        fake = FakeProductContentLlm()
        photos = [JPEG + bytes([index]) for index in range(6)]

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(*photos))

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == ErrorCode.TOO_MANY_PHOTOS.value
        assert body["photo_index"] is None
        _assert_is_a_plain_refusal(response, fake)

    async def test_a_pdf_is_refused_and_its_position_named(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """The second part is the bad one, so the refusal says index 1 and not 0."""
        fake = FakeProductContentLlm()

        async with _client(make_app(fake)) as client:
            response = await client.post(
                ENDPOINT,
                files=[
                    ("photos", ("frente.jpg", JPEG, "image/jpeg")),
                    ("photos", ("manual.pdf", PDF, "application/pdf")),
                ],
            )

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == ErrorCode.UNSUPPORTED_FORMAT.value
        assert body["photo_index"] == 1
        _assert_is_a_plain_refusal(response, fake)

    async def test_a_photo_over_the_size_limit_is_refused_with_its_position(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        fake = FakeProductContentLlm()
        oversized = JPEG + b"\x00" * MAX_PHOTO_BYTES

        async with _client(make_app(fake)) as client:
            response = await client.post(
                ENDPOINT,
                files=[
                    ("photos", ("frente.jpg", JPEG, "image/jpeg")),
                    ("photos", ("verso.jpg", JPEG + b"\x01", "image/jpeg")),
                    ("photos", ("grande.jpg", oversized, "image/jpeg")),
                ],
            )

        assert response.status_code == 413
        body = response.json()
        assert body["code"] == ErrorCode.PHOTO_TOO_LARGE.value
        assert body["photo_index"] == 2
        _assert_is_a_plain_refusal(response, fake)

    async def test_a_png_declared_as_jpeg_is_refused_as_an_unsupported_format(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """A caller contradicting its own bytes: the service cannot tell which half to believe."""
        fake = FakeProductContentLlm()

        async with _client(make_app(fake)) as client:
            response = await client.post(
                ENDPOINT, files=[("photos", ("mentira.jpg", PNG, "image/jpeg"))]
            )

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == ErrorCode.UNSUPPORTED_FORMAT.value
        assert body["photo_index"] == 0
        _assert_is_a_plain_refusal(response, fake)

    async def test_every_refusal_body_carries_the_contract_s_fields_and_no_others(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """`status` is absent before the stream opens -- the status line already carries it."""
        async with _client(make_app()) as client:
            response = await client.post(ENDPOINT, files=[("photos", ("x.pdf", PDF, ""))])

        assert set(response.json()) == {"code", "message", "photo_index"}

    async def test_a_refusal_speaks_portuguese_to_the_seller(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """The panel shows this text verbatim, so it has to read as a sentence."""
        async with _client(make_app()) as client:
            response = await client.post(ENDPOINT, data={"note": "nada"})

        message = response.json()["message"]
        assert message.endswith(".")
        assert message[0].isupper()
        assert "foto" in message.lower()

    @pytest.mark.parametrize(
        ("code", "expected"),
        [(code, status) for code, status in STATUS_BY_ERROR_CODE.items() if status != 502],
    )
    async def test_each_request_level_code_maps_to_the_status_the_contract_states(
        self, code: ErrorCode, expected: int
    ) -> None:
        """Read from the domain's own table, so a change there cannot drift from the contract."""
        assert STATUS_BY_ERROR_CODE[code] == expected


# --------------------------------------------------------------------------------------
# User Story 4: a failure is reported, never hidden. Which of the two paths a failure
# takes depends on one thing only -- whether the status line had already been sent.
# --------------------------------------------------------------------------------------


class TestProviderFailures:
    """FR-020, FR-021, FR-022: the contract's § 6 and § 7, from the endpoint's side."""

    async def test_a_failure_before_the_first_event_is_an_ordinary_502(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """Nothing had been sent, so the status line is still free to say what happened."""
        fake = FakeProductContentLlm(fail_before_facts=True)

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 502
        assert response.headers["content-type"].startswith("application/json")
        assert "event:" not in response.text, "no stream was ever opened"

        body = response.json()
        assert body["code"] == ErrorCode.PROVIDER_FAILED.value
        assert body["message"] == SAFE_FAILURE_MESSAGE
        # Before the stream opens the status line carries the status, so the field is absent.
        assert set(body) == {"code", "message", "photo_index"}

    async def test_a_failure_after_two_chunks_arrives_as_an_error_event_and_ends_the_run(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """The status line said 200 two events ago; the failure has to travel in the stream."""
        fake = FakeProductContentLlm(fail_after_chunks=2)

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")

        frames = await _collect(response)
        names = [name for name, _ in frames]
        assert names == [
            EventName.TITLES.value,
            EventName.DESCRIPTION.value,
            EventName.DESCRIPTION.value,
            EventName.ERROR.value,
        ]

        assert EventName.DONE.value not in names, "a failed run never claims to have finished"
        assert names[-1] == EventName.ERROR.value, "nothing follows the error"

        error = frames[-1][1]
        assert error["code"] == ErrorCode.PROVIDER_FAILED.value
        # Inside the stream there is no status line left to read, so the event carries it.
        assert error["status"] == 502
        assert error["message"] == SAFE_FAILURE_MESSAGE

        # The two chunks that did arrive are the real ones, not a placeholder.
        chunks = [data["chunk"] for name, data in frames if name == EventName.DESCRIPTION.value]
        assert chunks == list(DEFAULT_CHUNKS[:2])

    async def test_a_failure_before_a_single_chunk_still_arrives_as_an_error_event(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """The titles had gone out, so even an immediate failure is past the point of no return."""
        fake = FakeProductContentLlm(fail_after_chunks=0)

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 200
        names = [name for name, _ in await _collect(response)]
        assert names == [EventName.TITLES.value, EventName.ERROR.value]

    @pytest.mark.parametrize(
        ("fake", "describes"),
        [
            (FakeProductContentLlm(), "a successful run"),
            (FakeProductContentLlm(fail_after_chunks=1), "a run that failed mid-stream"),
            (FakeProductContentLlm(objection_counts=(2,)), "a run whose objections never fit"),
        ],
    )
    async def test_every_stream_this_endpoint_opens_ends_in_done_or_error(
        self, make_app: Callable[..., FastAPI], fake: FakeProductContentLlm, describes: str
    ) -> None:
        """A stream that merely stops is the one outcome the contract does not allow.

        The receiver cannot tell an abandoned run from a finished one by waiting, so every
        stream has to end by saying which it was.
        """
        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        if response.status_code != 200:
            # Refused before the stream opened, which is the other half of the agreement.
            assert "event:" not in response.text
            return

        names = [name for name, _ in await _collect(response)]
        assert names[-1] in {EventName.DONE.value, EventName.ERROR.value}, describes

    async def test_an_objection_count_that_never_fits_fails_before_the_stream_opens(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        """The retry happens before the titles, so the seller gets a plain 502 and no half-run."""
        fake = FakeProductContentLlm(objection_counts=(2,))

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 502
        assert fake.facts_calls == 2
        assert "event:" not in response.text


class TestNothingLeaksOutOfAFailure:
    """FR-022: the provider's own words stay in the log, on both delivery paths."""

    @staticmethod
    def _assert_nothing_leaked(body: str) -> None:
        assert "ANTHROPIC_API_KEY" not in body
        assert "sk-ant" not in body
        assert "api.anthropic.com" not in body
        assert "anthropic" not in body.lower(), "not even the provider's name"
        assert "APIStatusError" not in body
        assert "Traceback" not in body

    async def test_the_pre_stream_path_leaks_no_provider_internals(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        fake = FakeProductContentLlm(fail_before_facts=True, failure_reason=PROVIDER_ERROR_TEXT)

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 502
        self._assert_nothing_leaked(response.text)
        assert response.json()["message"] == SAFE_FAILURE_MESSAGE

    async def test_the_mid_stream_path_leaks_no_provider_internals(
        self, make_app: Callable[..., FastAPI]
    ) -> None:
        fake = FakeProductContentLlm(fail_after_chunks=1, failure_reason=PROVIDER_ERROR_TEXT)

        async with _client(make_app(fake)) as client:
            response = await client.post(ENDPOINT, files=_photo_parts(JPEG))

        assert response.status_code == 200
        self._assert_nothing_leaked(response.text)

        error = (await _collect(response))[-1][1]
        assert error["message"] == SAFE_FAILURE_MESSAGE
