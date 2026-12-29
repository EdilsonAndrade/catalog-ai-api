"""End-to-end: the seller's journey through `POST /v1/product-content`.

One test per user story, driven through the real HTTP stack, as Principle II requires. This
file covers User Story 1 -- "the seller gets real draft content from photos and a note". The
stories that follow (trust, refusals, failures) add their own tests here.

The provider is a stand-in: Principle III forbids a live model outside `tests/live/`. What is
end-to-end about these tests is the journey -- multipart in, an event stream out -- not the
provider.
"""

import json
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from catalog_ai.application.errors import SAFE_FAILURE_MESSAGE
from catalog_ai.domain.product_content import (
    LONG_TITLE_LIMIT,
    MAX_PHOTO_BYTES,
    RESULT_EVENT_ORDER,
    SHORT_TITLE_LIMIT,
    Dimensions,
    DimensionSource,
    ErrorCode,
    EventName,
)
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import DEFAULT_CHUNKS, FakeProductContentLlm

ENDPOINT = "/v1/product-content"

TEXT_ONLY = {"generate_images": "false"}
"""Every test here is about the text pipeline, so it asks for the text and nothing else.

Since contract 1.1 reads an absent `generate_images` as *true*, leaving it out would make each
of these runs call the image provider too. The compatibility promise -- that a request sending
no switches still carries the 1.0 text sequence -- is asserted in `test_product_images.py`,
where it belongs, rather than ridden on by every test in this file.
"""
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 128


def _frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in body.split("\n\n"):
        if not block:
            continue
        name, data = block.split("\n")
        parsed.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return parsed


def _names(body: str) -> list[str]:
    return [name for name, _ in _frames(body)]


def _collapsed(names: list[str]) -> list[str]:
    """The event names with `description`'s repeats collapsed to one."""
    return [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]


def test_one_photo_and_no_note_streams_the_whole_result(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario 3: the run succeeds on the photos alone."""
    fake = FakeProductContentLlm()
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT, files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))], data=TEXT_ONLY
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    names = _names(response.text)
    assert _collapsed(names) == [event.value for event in RESULT_EVENT_ORDER]
    assert names[-1] == EventName.DONE.value

    assert fake.notes == ["", ""], "absent and empty are the same thing to the provider"
    assert [len(batch) for batch in fake.photo_batches] == [1, 1]


def test_five_photos_and_a_note_naming_the_second_keep_their_order(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario 4: "a segunda foto" means the second one the seller sent."""
    photos = [JPEG + bytes([index]) for index in range(5)]
    fake = FakeProductContentLlm()
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT,
        files=[
            ("photos", (f"foto-{index}.jpg", data, "image/jpeg"))
            for index, data in enumerate(photos)
        ],
        data={"note": "A segunda foto tem uma trena do lado.", **TEXT_ONLY},
    )

    assert response.status_code == 200

    frames = _frames(response.text)
    assert _collapsed([name for name, _ in frames]) == [event.value for event in RESULT_EVENT_ORDER]

    # The order the seller sent them in is the order the provider was asked to reason about.
    assert len(fake.photo_batches) == 2
    for batch in fake.photo_batches:
        assert [photo.data for photo in batch] == photos
        assert [photo.index for photo in batch] == [0, 1, 2, 3, 4]

    assert fake.notes == ["A segunda foto tem uma trena do lado."] * 2

    # And the description arrived in pieces that join back into the whole text, unchanged.
    chunks = [data["chunk"] for name, data in frames if name == EventName.DESCRIPTION.value]
    assert len(chunks) == len(DEFAULT_CHUNKS)
    assert "".join(chunks) == "".join(DEFAULT_CHUNKS)


# --------------------------------------------------------------------------------------
# User Story 2: the seller can trust what comes back. The three dimension cases, each
# driven the way the seller drives them -- a note, a reference object, or neither.
# --------------------------------------------------------------------------------------


def test_a_size_stated_in_the_note_arrives_as_a_prompt_measurement(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario 1: the seller wrote the size, so the size is his fact, not a guess."""
    stated = Dimensions(length_cm=30, width_cm=20, height_cm=12, source=DimensionSource.PROMPT)
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(dimensions=stated))

    response = client.post(
        ENDPOINT,
        files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))],
        data={"note": "Mede 30 x 20 x 12 cm.", **TEXT_ONLY},
    )

    assert response.status_code == 200
    dimensions = dict(_frames(response.text))[EventName.DIMENSIONS.value]
    assert dimensions["source"] == DimensionSource.PROMPT.value
    assert (dimensions["length_cm"], dimensions["width_cm"], dimensions["height_cm"]) == (
        30,
        20,
        12,
    )


def test_a_size_read_from_a_tape_measure_arrives_as_an_estimate(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario 2: a reference object in shot is an estimate, and says so."""
    estimated = Dimensions(
        length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.PHOTO_ESTIMATE
    )
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(dimensions=estimated))

    response = client.post(
        ENDPOINT,
        files=[
            ("photos", ("frente.jpg", JPEG, "image/jpeg")),
            ("photos", ("trena.jpg", JPEG + b"\x01", "image/jpeg")),
        ],
        data={"note": "A segunda foto tem uma trena do lado.", **TEXT_ONLY},
    )

    assert response.status_code == 200
    dimensions = dict(_frames(response.text))[EventName.DIMENSIONS.value]
    assert dimensions["source"] == DimensionSource.PHOTO_ESTIMATE.value
    for measurement in ("length_cm", "width_cm", "height_cm"):
        assert dimensions[measurement] is not None


def test_no_basis_for_a_size_arrives_as_unknown_with_every_measurement_null(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario 5: admitting the size is unknown beats filling the shape in."""
    unknown = Dimensions(source=DimensionSource.UNKNOWN)
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(dimensions=unknown))

    response = client.post(
        ENDPOINT, files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))], data=TEXT_ONLY
    )

    assert response.status_code == 200
    dimensions = dict(_frames(response.text))[EventName.DIMENSIONS.value]
    assert dimensions["source"] == DimensionSource.UNKNOWN.value
    for measurement in ("length_cm", "width_cm", "height_cm"):
        # Null, present. A missing key and a null one are different things to a typed parser.
        assert measurement in dimensions
        assert dimensions[measurement] is None


def test_the_titles_that_reach_the_seller_are_always_within_their_marketplace_limits(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """FR-010, FR-011: whatever the model wrote, what arrives fits Mercado Livre and Shopee."""
    fake = FakeProductContentLlm(titles=("palavra " * 20, "palavra " * 40))
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT, files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))], data=TEXT_ONLY
    )

    assert response.status_code == 200
    titles = dict(_frames(response.text))[EventName.TITLES.value]
    assert 0 < len(titles["short"]) <= SHORT_TITLE_LIMIT
    assert 0 < len(titles["long"]) <= LONG_TITLE_LIMIT


# --------------------------------------------------------------------------------------
# User Story 3: a request that breaks the agreement is refused plainly, and one that sits
# exactly on the boundary is accepted. The boundary is where a limit is actually tested.
# --------------------------------------------------------------------------------------


def test_a_request_with_no_photo_is_refused_as_json_and_never_as_a_stream(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario: the seller sent a note and forgot the photos."""
    fake = FakeProductContentLlm()
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(ENDPOINT, data={"note": "Suporte de headset preto."})

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["code"] == ErrorCode.NO_PHOTO.value
    assert "event:" not in response.text
    assert fake.calls == [], "the provider was never contacted, so the refusal cost nothing"


def test_five_photos_each_exactly_at_the_size_limit_are_accepted(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """The boundary is inclusive: 5 MB is allowed, and only more than 5 MB is not.

    Driven at the real limit rather than near it, because an off-by-one in a size check is
    invisible to a test that sends 1 KB.
    """
    at_the_limit = [
        (JPEG + bytes([index]) + b"\x00" * MAX_PHOTO_BYTES)[:MAX_PHOTO_BYTES] for index in range(5)
    ]
    assert {len(photo) for photo in at_the_limit} == {MAX_PHOTO_BYTES}

    fake = FakeProductContentLlm()
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT,
        files=[
            ("photos", (f"foto-{index}.jpg", data, "image/jpeg"))
            for index, data in enumerate(at_the_limit)
        ],
        data=TEXT_ONLY,
    )

    assert response.status_code == 200
    assert _names(response.text)[-1] == EventName.DONE.value
    assert [len(batch) for batch in fake.photo_batches] == [5, 5]


# --------------------------------------------------------------------------------------
# User Story 4: a failure is reported, never hidden. The same provider failure takes two
# different shapes depending on when it happens, and the seller can act on both.
# --------------------------------------------------------------------------------------


def test_a_provider_failure_before_the_stream_reaches_the_seller_as_a_502(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Nothing had been promised yet, so the whole request fails cleanly."""
    fake = FakeProductContentLlm(fail_before_facts=True)
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT,
        files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))],
        data={"note": "Suporte de headset preto fosco.", **TEXT_ONLY},
    )

    assert response.status_code == 502
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["code"] == ErrorCode.PROVIDER_FAILED.value
    assert response.json()["message"] == SAFE_FAILURE_MESSAGE
    assert "event:" not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text


def test_a_provider_failure_after_the_titles_reaches_the_seller_as_an_error_event(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Acceptance scenario: the panel showed the titles, then the run died.

    The seller must be told, and told in a way that cannot be mistaken for a finished run --
    which is why `done` is absent and `error` is last.
    """
    fake = FakeProductContentLlm(fail_after_chunks=1)
    client = make_client(make_settings(), content_llm=fake)

    response = client.post(
        ENDPOINT, files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))], data=TEXT_ONLY
    )

    assert response.status_code == 200
    frames = _frames(response.text)
    names = [name for name, _ in frames]

    assert names == [
        EventName.TITLES.value,
        EventName.DESCRIPTION.value,
        EventName.ERROR.value,
    ]
    assert EventName.DONE.value not in names

    error = frames[-1][1]
    assert error["code"] == ErrorCode.PROVIDER_FAILED.value
    assert error["status"] == 502
    assert error["message"] == SAFE_FAILURE_MESSAGE
    assert "ANTHROPIC_API_KEY" not in response.text
    assert "api.anthropic.com" not in response.text
