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

from catalog_ai.domain.product_content import RESULT_EVENT_ORDER, EventName
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import DEFAULT_CHUNKS, FakeProductContentLlm

ENDPOINT = "/v1/product-content"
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

    response = client.post(ENDPOINT, files=[("photos", ("frente.jpg", JPEG, "image/jpeg"))])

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
        data={"note": "A segunda foto tem uma trena do lado."},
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
