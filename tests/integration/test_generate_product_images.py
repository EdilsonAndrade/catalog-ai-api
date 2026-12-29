"""Integration test: the image use case against a fake provider.

Crosses a boundary (the port), so Principle II asks for an integration test; calls no live model,
so Principle III is satisfied. The real normalisation pipeline runs, because the fake returns a
real PNG -- so these tests exercise the whole path from "the provider answered" to "a
`GeneratedImage` exists", and the only thing stood in for is the network.

What is being checked here is behaviour the specification names and a unit test cannot see:
concurrency staying inside its bound, images arriving as they finish rather than in order, and
one image's failure not costing the others.
"""

import asyncio
from collections.abc import Sequence

import pytest

from catalog_ai.application.use_cases.generate_product_images import generate_product_images
from catalog_ai.domain.product_content import Photo
from catalog_ai.domain.product_image import (
    IMAGE_RETRIES,
    MAX_IMAGE_BYTES,
    OUTPUT_EDGE_PX,
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    ImageKind,
    ImageRequest,
)
from catalog_ai.infrastructure.image_pipeline import normalise
from tests.fakes import FakeProductImageLlm, tiny_png

pytestmark = pytest.mark.anyio


def _photos(count: int = 1) -> list[Photo]:
    return [Photo(index=index, media_type="image/png", data=tiny_png()) for index in range(count)]


async def _collect(
    fake: FakeProductImageLlm,
    *,
    scene_count: int = 3,
    instruction: str = "",
    concurrency: int = 3,
) -> list[GeneratedImage]:
    return [
        image
        async for image in generate_product_images(
            fake,
            _photos(),
            ImageRequest(scene_count=scene_count, scene_instruction=instruction),
            normalise=normalise,
            concurrency=concurrency,
        )
    ]


async def test_the_requested_number_of_scene_images_is_produced() -> None:
    images = await _collect(FakeProductImageLlm(), scene_count=3)

    assert len(images) == 3
    assert {image.kind for image in images} == {ImageKind.SCENE}
    assert sorted(image.position for image in images) == [0, 1, 2]


async def test_every_delivered_image_satisfies_the_contracts_promises() -> None:
    """The pipeline really ran: the fake returns a 64x64 PNG and what arrives is a 1200x1200
    JPEG under the ceiling. Nothing here is mocked into conformance."""
    from io import BytesIO

    from PIL import Image

    images = await _collect(FakeProductImageLlm())

    for image in images:
        assert image.media_type == OUTPUT_MEDIA_TYPE
        assert len(image.data) <= MAX_IMAGE_BYTES
        decoded = Image.open(BytesIO(image.data))
        assert decoded.size == (OUTPUT_EDGE_PX, OUTPUT_EDGE_PX)
        assert decoded.format == "JPEG"


async def test_images_arrive_as_they_finish_rather_than_in_request_order() -> None:
    """Which is why `position` is carried in the event instead of being inferred from arrival.

    The first image is made slow, so it must arrive last while still carrying position 0.
    """
    fake = FakeProductImageLlm(stall_variations=(0,), stall_seconds=0.15)

    images = await _collect(fake, scene_count=3)

    assert len(images) == 3
    assert images[-1].position == 0, "the slow image should arrive last"
    assert sorted(image.position for image in images) == [0, 1, 2]


async def test_concurrency_never_exceeds_the_configured_bound() -> None:
    """Unbounded concurrency invites a rate limit and the worst failure mode available: all
    nine images failing at once. The semaphore is what prevents it, so it is measured."""
    in_flight = 0
    peak = 0

    class _Counting(FakeProductImageLlm):
        async def generate_image(
            self,
            photos: Sequence[Photo],
            instruction: str,
            kind: ImageKind,
            variation: int,
        ) -> bytes:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            try:
                await asyncio.sleep(0.02)
                return await super().generate_image(photos, instruction, kind, variation)
            finally:
                in_flight -= 1

    images = await _collect(_Counting(), scene_count=9, concurrency=2)

    assert len(images) == 9
    assert peak <= 2, f"{peak} calls were in flight at once, bound was 2"


async def test_a_failing_image_is_retried_exactly_once() -> None:
    """The constitution's third principle in its narrowest form. Counted, not trusted."""
    fake = FakeProductImageLlm(fail_variations=(1,))

    await _collect(fake, scene_count=3)

    assert fake.attempts_for(1) == 1 + IMAGE_RETRIES == 2
    assert fake.attempts_for(0) == 1, "an image that succeeded must not be retried"


async def test_an_image_rescued_by_its_retry_is_delivered() -> None:
    """One transient hiccup should not cost the seller a photograph."""
    fake = FakeProductImageLlm(fail_variations=(1,), fail_times=1)

    images = await _collect(fake, scene_count=3)

    assert len(images) == 3
    assert fake.attempts_for(1) == 2


async def test_an_image_that_fails_twice_costs_only_itself() -> None:
    """FR-025a: good photographs are never discarded because a sibling failed."""
    fake = FakeProductImageLlm(fail_variations=(1,))

    images = await _collect(fake, scene_count=3)

    assert len(images) == 2
    assert sorted(image.position for image in images) == [0, 2]


async def test_undecodable_bytes_are_retried_like_any_other_provider_failure() -> None:
    """A provider that answered with something that is not a picture has failed, so it gets the
    same single retry rather than being treated as a finished image."""
    fake = FakeProductImageLlm(undecodable_variations=(2,))

    images = await _collect(fake, scene_count=3)

    assert len(images) == 2
    assert fake.attempts_for(2) == 2


async def test_an_image_over_the_byte_ceiling_is_not_retried() -> None:
    """The same scene would encode to the same size, so a retry is a second cost for the same
    answer. It is dropped, not attempted again."""
    fake = FakeProductImageLlm()

    images = [
        image
        async for image in generate_product_images(
            fake,
            _photos(),
            ImageRequest(scene_count=3),
            normalise=lambda _: None,  # always over the ceiling
            concurrency=3,
        )
    ]

    assert images == []
    assert [fake.attempts_for(position) for position in range(3)] == [1, 1, 1]


async def test_a_hung_image_times_out_without_taking_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-023's per-image limit. Patched short so the suite stays fast."""
    monkeypatch.setattr(
        "catalog_ai.application.use_cases.generate_product_images.PER_IMAGE_TIMEOUT_SECONDS",
        0.05,
    )
    fake = FakeProductImageLlm(stall_variations=(1,), stall_seconds=5)

    images = await _collect(fake, scene_count=3)

    assert sorted(image.position for image in images) == [0, 2]
    # Timed out twice: the limit wraps each attempt, so the retry got its own budget.
    assert fake.attempts_for(1) == 2


async def test_every_photo_and_the_note_reach_the_provider() -> None:
    fake = FakeProductImageLlm()

    await _collect(fake, scene_count=3, instruction="Numa mesa de madeira clara.")

    assert all(note == "Numa mesa de madeira clara." for note in fake.instructions)
    assert all(len(batch) == 1 for batch in fake.photo_batches)


async def test_a_consumer_that_stops_early_leaves_no_call_running() -> None:
    """A disconnected seller must not leave provider calls billing in the background.

    `as_completed` does not cancel what it has not awaited, so the generator does it on the way
    out. Without that, abandoning a nine-image run would keep paying for eight of them.
    """
    fake = FakeProductImageLlm(stall_variations=(1, 2), stall_seconds=5)

    produced = generate_product_images(
        fake,
        _photos(),
        ImageRequest(scene_count=3),
        normalise=normalise,
        concurrency=3,
    )
    first = await anext(produced)
    await produced.aclose()

    assert first.position == 0
    # Nothing left behind: every task this run created is finished or cancelled.
    pending = [task for task in asyncio.all_tasks() if task.get_name().startswith("scene-image-")]
    assert pending == []
