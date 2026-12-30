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

from catalog_ai.domain.product_content import (
    RESULT_EVENT_ORDER,
    Dimensions,
    DimensionSource,
    ErrorCode,
    EventName,
)
from catalog_ai.domain.product_image import (
    DEFAULT_SCENE_IMAGES,
    MAX_IMAGE_BYTES,
    OUTPUT_EDGE_PX,
)
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import (
    PROVIDER_ERROR_TEXT,
    FakeProductContentLlm,
    FakeProductImageLlm,
    tiny_png,
)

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
    generate_images: bool | None = True,
    generate_text: bool | None = None,
    generate_objections: bool | None = None,
    image_count: int | None = None,
) -> Any:
    """One request, with each switch sent only when it is not `None`.

    `None` means the field is left out of the form altogether, which is how a contract 1.0
    caller and the "absent means yes" rule are tested -- sending `"true"` would prove something
    else entirely.
    """
    files = [
        ("photos", (f"foto{index}.jpg", JPEG + bytes([index]), "image/jpeg"))
        for index in range(photos)
    ]
    switches = {
        "generate_images": generate_images,
        "generate_text": generate_text,
        "generate_objections": generate_objections,
    }
    data: dict[str, str] = {
        field: str(value).lower() for field, value in switches.items() if value is not None
    }
    if note is not None:
        data["note"] = note
    if image_count is not None:
        data["image_count"] = str(image_count)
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


def test_each_part_can_be_switched_off(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 2, over HTTP: three runs, each missing exactly the part it switched off.

    Driven as one test over three requests rather than three tests, because what User Story 2
    promises is the *independence* of the parts -- that switching one off leaves the others
    untouched. Three separate tests would each prove an absence; together, here, they prove
    that only the absence asked for happened.
    """
    text_events = {EventName.TITLES.value, EventName.DESCRIPTION.value}
    image_events = {EventName.IMAGE.value, EventName.IMAGE_SUMMARY.value}

    def _run(**switches: bool) -> tuple[list[str], FakeProductContentLlm, FakeProductImageLlm]:
        content = FakeProductContentLlm()
        images = FakeProductImageLlm()
        client = make_client(make_settings(), content_llm=content, image_llm=images)
        response = _post(client, note="Suporte de headset preto fosco.", **switches)
        assert response.status_code == 200
        return _names(response.text), content, images

    # Images off: the text is whole, and the image provider is never contacted at all.
    names, content, images = _run(generate_images=False)
    assert set(names) & image_events == set()
    assert text_events <= set(names)
    assert EventName.OBJECTIONS.value in names
    assert images.attempts == [], "switching images off must not merely discard them"

    # Text off: the titles and the description are gone, and so is their provider call. The
    # dimensions stay -- contract 1.1 §1 scopes `generate_text` to the titles and description.
    names, content, images = _run(generate_text=False)
    assert set(names) & text_events == set()
    assert names[0] == EventName.DIMENSIONS.value
    assert EventName.OBJECTIONS.value in names
    assert EventName.IMAGE.value in names
    assert content.description_calls == 0

    # Objections off: everything else survives, and the facts call still happened for the rest.
    names, content, images = _run(generate_objections=False)
    assert EventName.OBJECTIONS.value not in names
    assert text_events <= set(names)
    assert image_events <= set(names)
    assert content.facts_calls == 1

    # Whatever was switched off, the run still ends the only way a run may end.
    for switched_off in ({"generate_images": False}, {"generate_text": False}):
        names, _, _ = _run(**switched_off)
        assert names[-1] == EventName.DONE.value


def test_a_request_sending_no_switches_still_carries_the_1_0_sequence(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """The compatibility promise, end to end: the storefront's current call keeps working.

    Contract 1.1 reads every absent switch as *true*, so this run produces images too. What 1.0
    guaranteed was the five text results in a fixed order and nothing about unknown events, so
    that is what is asserted -- against a receiver that ignores what it does not recognise.
    """
    images = FakeProductImageLlm()
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(),
        image_llm=images,
    )

    response = _post(client, generate_images=None)

    assert response.status_code == 200
    names = _names(response.text)

    known = {event.value for event in RESULT_EVENT_ORDER}
    text_only = [name for name in names if name in known]
    collapsed = [
        name for index, name in enumerate(text_only) if index == 0 or text_only[index - 1] != name
    ]
    assert collapsed == [event.value for event in RESULT_EVENT_ORDER]

    # Absent means yes, so the images really were generated: without this the test above would
    # pass just as well against a service that had quietly stopped producing them.
    assert len(_payloads(response.text, EventName.IMAGE)) == DEFAULT_SCENE_IMAGES
    assert len(images.attempts) == DEFAULT_SCENE_IMAGES


def test_a_run_that_asks_for_nothing_is_refused_without_touching_a_provider(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """FR-002 over HTTP: a plain 400, a JSON body, and not one provider call."""
    content = FakeProductContentLlm()
    images = FakeProductImageLlm()
    client = make_client(make_settings(), content_llm=content, image_llm=images)

    response = _post(
        client,
        generate_images=False,
        generate_text=False,
        generate_objections=False,
    )

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["code"] == ErrorCode.NOTHING_REQUESTED.value

    assert content.calls == []
    assert images.attempts == []


def test_requested_count_is_honoured(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 4 over HTTP: ask for five, get five, and be told five were asked for."""
    images = FakeProductImageLlm()
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    response = _post(client, image_count=5, note="Suporte de headset preto fosco.")

    assert response.status_code == 200
    assert len(_payloads(response.text, EventName.IMAGE)) == 5

    summary = _payloads(response.text, EventName.IMAGE_SUMMARY)[0]
    assert summary["requested"] == 5
    assert summary["delivered"] == 5
    assert len(images.attempts) == 5

    # Every position in the set arrives exactly once, whatever order they finished in.
    positions = sorted(image["position"] for image in _payloads(response.text, EventName.IMAGE))
    assert positions == [0, 1, 2, 3, 4]


def test_a_count_outside_the_range_is_refused_without_spending_anything(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 4's other half: the refusal is plain, and free."""
    content = FakeProductContentLlm()
    images = FakeProductImageLlm()
    client = make_client(make_settings(), content_llm=content, image_llm=images)

    response = _post(client, image_count=12)

    assert response.status_code == 400
    assert response.json()["code"] == ErrorCode.INVALID_IMAGE_COUNT.value
    assert content.calls == []
    assert images.attempts == []


def test_measurement_image_only_when_the_size_is_real(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 5 over HTTP, both halves, because the rule is "only when".

    A stated size produces one measurement image on top of the scene images, and the summary
    says so. No size at all produces none, and the summary says that too -- which is the only
    way a panel can tell "there is no measurement image" from "it failed".
    """
    with_size = FakeProductImageLlm()
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(
            dimensions=Dimensions(
                length_cm=10, width_cm=15, height_cm=20, source=DimensionSource.PROMPT
            )
        ),
        image_llm=with_size,
    )

    response = _post(client, note="Mede 10 x 15 x 20 cm.")

    assert response.status_code == 200
    images = _payloads(response.text, EventName.IMAGE)
    kinds = [image["kind"] for image in images]
    assert kinds.count("scene") == DEFAULT_SCENE_IMAGES
    assert kinds.count("measurement") == 1, "the measurement image rides on top of the scenes"

    summary = _payloads(response.text, EventName.IMAGE_SUMMARY)[0]
    assert summary["measurement_included"] is True
    assert summary["requested"] == DEFAULT_SCENE_IMAGES
    assert summary["delivered"] == DEFAULT_SCENE_IMAGES + 1

    # The same request with nothing to go on gets no measurement image at all.
    without_size = FakeProductImageLlm()
    client = make_client(
        make_settings(), content_llm=FakeProductContentLlm(), image_llm=without_size
    )

    response = _post(client, note="Suporte de headset preto fosco.")

    assert response.status_code == 200
    dimensions = _payloads(response.text, EventName.DIMENSIONS)[0]
    assert dimensions["source"] == "unknown"
    assert all(image["kind"] == "scene" for image in _payloads(response.text, EventName.IMAGE))
    assert _payloads(response.text, EventName.IMAGE_SUMMARY)[0]["measurement_included"] is False


def test_a_size_known_only_in_part_still_yields_a_measurement_image(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """The 2026-12-29 amendment, end to end: "20cm de altura" is enough to draw."""
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(
            dimensions=Dimensions(height_cm=20, source=DimensionSource.PROMPT)
        ),
        image_llm=FakeProductImageLlm(),
    )

    response = _post(client, note="este produto tem 20cm de altura")

    assert response.status_code == 200
    kinds = [image["kind"] for image in _payloads(response.text, EventName.IMAGE)]
    assert kinds.count("measurement") == 1
    assert _payloads(response.text, EventName.IMAGE_SUMMARY)[0]["measurement_included"] is True


def test_image_failure_keeps_the_text(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 6 over HTTP: the images fail, and the seller keeps everything else.

    This is the promise the whole feature rests on commercially -- a seller who paid for a
    generation and lost their title because a picture failed would stop using the panel.
    """
    images = FakeProductImageLlm(fail_variations={0, 1, 2})
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    response = _post(client, note="Suporte de headset preto fosco.")

    assert response.status_code == 200, "the status was decided by the titles, long before"
    frames = _frames(response.text)
    names = [name for name, _ in frames]

    # Every text result arrived, in the order the contract fixes.
    known = {event.value for event in RESULT_EVENT_ORDER}
    text_only = [name for name in names if name in known and name != EventName.DONE.value]
    collapsed = [
        name for index, name in enumerate(text_only) if index == 0 or text_only[index - 1] != name
    ]
    assert collapsed == [event.value for event in RESULT_EVENT_ORDER if event is not EventName.DONE]

    # And the failure is named, in the seller's language, as the images and not the run.
    assert names[-1] == EventName.ERROR.value
    error = _payloads(response.text, EventName.ERROR)[0]
    assert error["code"] == ErrorCode.IMAGE_PROVIDER_FAILED.value
    assert error["status"] == 502
    assert "imagens" in error["message"].lower()
    assert "texto" in error["message"].lower(), "the message must say what survived"

    # An error ends the run: no `done` follows it.
    assert EventName.DONE.value not in names
    # Each image was attempted exactly twice -- once, then the single retry.
    assert [images.attempts_for(position) for position in range(DEFAULT_SCENE_IMAGES)] == [2, 2, 2]

    # Nothing of the provider's own words reached the seller.
    assert PROVIDER_ERROR_TEXT not in response.text


def test_one_image_failing_costs_only_that_image(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """FR-025a end to end: the survivors arrive, and the shortfall is stated plainly."""
    images = FakeProductImageLlm(fail_variations={1})
    client = make_client(make_settings(), content_llm=FakeProductContentLlm(), image_llm=images)

    response = _post(client, note="Suporte de headset preto fosco.")

    assert response.status_code == 200
    delivered = _payloads(response.text, EventName.IMAGE)
    assert len(delivered) == DEFAULT_SCENE_IMAGES - 1

    summary = _payloads(response.text, EventName.IMAGE_SUMMARY)[0]
    assert (summary["requested"], summary["delivered"]) == (DEFAULT_SCENE_IMAGES, 2)
    # The run finished: a missing photograph is a shortfall, not a failure.
    assert _names(response.text)[-1] == EventName.DONE.value


def test_images_and_text_in_one_run(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """User Story 3's service half: one run carries everything the one click applies.

    The panel applies the text and the chosen photographs together, which is only possible
    because a single run produces both. This asserts the service side of that: one request,
    one stream, both kinds of result, in the agreed order.
    """
    client = make_client(
        make_settings(),
        content_llm=FakeProductContentLlm(),
        image_llm=FakeProductImageLlm(),
    )

    response = _post(client, note="Suporte de headset preto fosco.")

    assert response.status_code == 200
    names = _names(response.text)

    # Everything the seller is about to apply came from this one run.
    assert EventName.TITLES.value in names
    assert EventName.DESCRIPTION.value in names
    assert EventName.OBJECTIONS.value in names
    assert names.count(EventName.IMAGE.value) == DEFAULT_SCENE_IMAGES
    assert names[-1] == EventName.DONE.value

    # Every image is whole and usable the moment it arrives -- the panel shows them as they
    # come, so an image that needed a later event to be complete would break that.
    for payload in _payloads(response.text, EventName.IMAGE):
        assert set(payload) == {"kind", "position", "media_type", "data_base64"}
        raw = base64.b64decode(payload["data_base64"], validate=True)
        assert len(raw) <= MAX_IMAGE_BYTES
        with Image.open(BytesIO(raw)) as decoded:
            decoded.load()
            assert decoded.size == (OUTPUT_EDGE_PX, OUTPUT_EDGE_PX)

    # The text is complete before the first image, so the panel can show it straight away.
    assert names.index(EventName.OBJECTIONS.value) < names.index(EventName.IMAGE.value)
