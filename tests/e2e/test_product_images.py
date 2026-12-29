"""End-to-end: the seller's journey through the image half of `POST /v1/product-content`.

One test per user story, through the real HTTP stack, as Principle II requires. This file covers
User Story 1 -- "the seller gets publishable photographs of the real product". The stories that
follow (the switches, the count, the measurement image, the failures) add their own tests here as
their phases land.

Both providers are stand-ins: Principle III forbids a live model outside `tests/live/`, and the
image provider is billed per image, so a test that reached it would cost money as well as break
the rule. What is end-to-end here is the journey -- multipart in, an event stream carrying real
JPEG bytes out -- not the provider.
"""

import base64
import json
from collections.abc import Callable
from io import BytesIO
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from catalog_ai.domain.product_content import RESULT_EVENT_ORDER, EventName
from catalog_ai.domain.product_image import (
    DEFAULT_SCENE_IMAGES,
    MAX_IMAGE_BYTES,
    OUTPUT_EDGE_PX,
)
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import FakeProductContentLlm, FakeProductImageLlm, tiny_png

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


def _payloads(body: str, event: EventName) -> list[dict[str, Any]]:
    return [payload for name, payload in _frames(body) if name == event.value]


def _post(
    client: TestClient,
    *,
    photos: int = 1,
    note: str | None = None,
    generate_images: bool = True,
) -> Any:
    files = [
        ("photos", (f"foto{index}.jpg", JPEG + bytes([index]), "image/jpeg"))
        for index in range(photos)
    ]
    data: dict[str, str] = {"generate_images": str(generate_images).lower()}
    if note is not None:
        data["note"] = note
    return client.post(ENDPOINT, files=files, data=data)


def test_a_seller_asking_for_images_gets_three_publishable_photographs(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 1, the whole of it, over HTTP.

    Acceptance scenario 1: at least three images, each at most 1 MB, each square. Checked by
    decoding the bytes that actually came down the wire rather than by trusting the event, so
    this test fails if anything between the provider and the socket breaks the promise.
    """
    images = FakeProductImageLlm()
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(),
        image_llm=images,
    )

    response = _post(client, note="Suporte de headset preto fosco.")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    delivered = _payloads(response.text, EventName.IMAGE)
    assert len(delivered) == DEFAULT_SCENE_IMAGES == 3

    for payload in delivered:
        assert payload["kind"] == "scene"
        assert payload["media_type"] == "image/jpeg"

        data = base64.b64decode(payload["data_base64"], validate=True)
        assert len(data) <= MAX_IMAGE_BYTES, "the 1 MB ceiling is a limit, not a target"

        decoded = Image.open(BytesIO(data))
        assert decoded.format == "JPEG"
        assert decoded.size == (OUTPUT_EDGE_PX, OUTPUT_EDGE_PX)

    # Each image carries its own place in the set, because they are sent as they finish.
    assert sorted(payload["position"] for payload in delivered) == [0, 1, 2]


def test_the_images_arrive_after_the_text_and_before_done(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """Contract 1.1 §2.1, over the wire: a 1.0 receiver that ignores the image events sees
    exactly the sequence it was written for."""
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(),
        image_llm=FakeProductImageLlm(),
    )

    response = _post(client)
    names = _names(response.text)

    assert names[-1] == EventName.DONE.value
    assert names[-2] == EventName.IMAGE_SUMMARY.value
    assert names.index(EventName.IMAGE.value) > names.index(EventName.OBJECTIONS.value)

    without_images = [
        name for name in names if name not in {EventName.IMAGE.value, EventName.IMAGE_SUMMARY.value}
    ]
    collapsed = [
        name
        for index, name in enumerate(without_images)
        if index == 0 or without_images[index - 1] != name
    ]
    assert collapsed == [name.value for name in RESULT_EVENT_ORDER]


def test_the_summary_closes_the_image_part(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(),
        image_llm=FakeProductImageLlm(),
    )

    response = _post(client)

    assert _payloads(response.text, EventName.IMAGE_SUMMARY) == [
        {"requested": 3, "delivered": 3, "measurement_included": False}
    ]


def test_a_run_that_does_not_ask_for_images_is_unchanged(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """The compatibility promise. The image provider is the *raising* stand-in here, so if the
    endpoint contacted it at all this test would fail with a traceback naming the caller."""
    client = make_client(make_settings(), content_llm=FakeProductContentLlm())

    response = _post(client, generate_images=False)
    names = _names(response.text)

    assert response.status_code == 200
    assert EventName.IMAGE.value not in names
    assert EventName.IMAGE_SUMMARY.value not in names
    assert names[-1] == EventName.DONE.value


def test_every_photo_reaches_the_image_provider_in_order(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """FR-011 needs the model to see every photograph to pick the clearest full view, and the
    contract makes photo order significant."""
    images = FakeProductImageLlm()
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    _post(client, photos=3, note="A segunda foto tem uma trena do lado.")

    assert images.photo_batches
    for batch in images.photo_batches:
        assert [photo.index for photo in batch] == [0, 1, 2]
    assert all("trena" in note for note in images.instructions)


def test_an_image_lost_after_its_retry_is_reported_not_hidden(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """FR-025a over the wire: the two that worked arrive, and the shortfall is stated.

    This is the behaviour that makes a partial set honest. Without the summary, two images would
    look exactly like a request for two.
    """
    images = FakeProductImageLlm(fail_variations=(1,))
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    response = _post(client)

    assert len(_payloads(response.text, EventName.IMAGE)) == 2
    assert _payloads(response.text, EventName.IMAGE_SUMMARY) == [
        {"requested": 3, "delivered": 2, "measurement_included": False}
    ]
    # The text of the same run is untouched by an image failing.
    assert EventName.TITLES.value in _names(response.text)
    assert _names(response.text)[-1] == EventName.DONE.value


def test_the_image_bytes_are_the_providers_picture_normalised(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """The colour the fake drew survives the whole path, so the pipeline really ran on the real
    bytes rather than on a placeholder."""
    images = FakeProductImageLlm(image=tiny_png(colour=(12, 200, 60)))
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    response = _post(client)

    data = base64.b64decode(_payloads(response.text, EventName.IMAGE)[0]["data_base64"])
    centre = Image.open(BytesIO(data)).getpixel((OUTPUT_EDGE_PX // 2, OUTPUT_EDGE_PX // 2))
    assert isinstance(centre, tuple)
    red, green, blue = centre[0], centre[1], centre[2]
    assert green > red and green > blue, f"expected the fake's green, got {centre}"
