"""The image part of a run: several provider calls turned into images as they finish.

An async generator of `GeneratedImage`, and nothing else. It never formats an event, never names
a provider and never touches a status code -- the API layer renders, the adapter behind the port
provides, and this decides what and how many.

Three decisions shape it, each recorded in research.md §6 and §7:

- **Concurrent, under a bound.** Nine images one after another could not fit any sensible budget;
  nine at once would invite a rate limit and give the worst failure mode available -- all nine
  failing together. A semaphore sized from settings is the middle.
- **Yielded as they complete, not in request order.** Which is why `GeneratedImage` carries its
  `position`: arrival order is not meaningful, so the panel sorts by the number in the event.
- **One retry per image, then give up on that image alone.** A single bad image costs one extra
  attempt, not the run.

Imports `domain` and the port alone; the guard in tests/unit/test_architecture.py keeps it so.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence

from catalog_ai.application.errors import ImageProviderFailure, ProviderFailure
from catalog_ai.application.ports import ProductImageLlmPort
from catalog_ai.domain.product_content import Photo
from catalog_ai.domain.product_image import (
    IMAGE_RETRIES,
    OUTPUT_MEDIA_TYPE,
    PER_IMAGE_TIMEOUT_SECONDS,
    GeneratedImage,
    ImageKind,
    ImageRequest,
    MeasurementOverlay,
    image_budget_seconds,
)

logger = logging.getLogger(__name__)

OverlayFn = Callable[[bytes, MeasurementOverlay], bytes | None]
"""Draw the measurement figures over a clean photograph, then encode it.

Injected for the same reason as `normalise`, and with the same shape: `None` means the result
could not be brought under the byte ceiling, and `ImageProviderFailure` means the provider's
bytes were not a picture at all.
"""

NormaliseFn = Callable[[bytes], bytes | None]
"""Square, resize and JPEG-encode provider bytes, or return None if they cannot fit.

A callable rather than a second port: it is one pure transformation with no configuration and no
failure modes of its own beyond "this is not an image", so a `typing.Protocol` with one method
would be ceremony. Injected rather than imported because the implementation is Pillow, which
lives in `infrastructure` -- and this layer may not import that one.
"""


async def generate_product_images(
    images: ProductImageLlmPort,
    photos: Sequence[Photo],
    request: ImageRequest,
    *,
    normalise: NormaliseFn,
    draw_overlay: OverlayFn | None = None,
    concurrency: int,
) -> AsyncIterator[GeneratedImage]:
    """Produce the requested scene images, yielding each as it is finished.

    `normalise` is injected rather than imported: it lives in `infrastructure` (it is Pillow),
    and this layer may not import that one. Passing it in keeps the dependency pointing inward
    and lets a unit test substitute a pass-through.

    An image that the provider could not produce after its retry, or that cannot be brought
    under the byte ceiling, is simply not yielded. The caller counts what arrived against what
    was asked for -- that count is what `image_summary` reports (FR-025a).

    When `request.overlay` is set, one measurement image is produced **in addition to** the
    scene images (FR-019, FR-020). It is started alongside them rather than after, so it costs
    the run no extra time, and it carries position `scene_count` -- the next one up, so the
    panel's ordering by position puts it last without a special case.

    `draw_overlay` is required whenever `request.overlay` is set; a request carrying figures
    with nothing able to draw them is a wiring mistake and raises rather than quietly producing
    a scene image where a measurement image was promised.

    Raises:
        ImageProviderFailure: never raised per image. Only the caller decides that producing
            nothing at all is a failure; this generator reports it by yielding nothing.
    """
    started = time.monotonic()
    limiter = asyncio.Semaphore(concurrency)

    logger.info(
        "image run starting: scenes=%d, measurement=%s, photos=%d, concurrency=%d, "
        "instruction_length=%d",
        request.scene_count,
        request.overlay is not None,
        len(photos),
        concurrency,
        # The instruction's length, never its text.
        len(request.scene_instruction),
    )

    if request.overlay is not None and draw_overlay is None:
        raise ValueError("a request carrying measurement figures needs a way to draw them")

    tasks = [
        asyncio.create_task(
            _one_image(
                images,
                photos,
                request.scene_instruction,
                ImageKind.SCENE,
                position,
                normalise=normalise,
                limiter=limiter,
            ),
            name=f"scene-image-{position}",
        )
        for position in range(request.scene_count)
    ]

    if request.overlay is not None and draw_overlay is not None:
        overlay = request.overlay
        tasks.append(
            asyncio.create_task(
                _one_image(
                    images,
                    photos,
                    # Deliberately not the seller's note: the measurement image wants a clean
                    # photograph on a plain background, and a note asking for a mossy rock
                    # would put the dimension lines over one.
                    "",
                    ImageKind.MEASUREMENT,
                    request.scene_count,
                    normalise=lambda raw: draw_overlay(raw, overlay),
                    limiter=limiter,
                ),
                name="measurement-image",
            )
        )

    delivered = 0
    budget = image_budget_seconds(request.scene_count)
    try:
        # One deadline over the whole image part (FR-023), applied per wait rather than once
        # around the loop. A single `asyncio.timeout` spanning these `yield` statements would
        # arm a cancellation that fires while this generator is suspended -- and the task it
        # would cancel is then whatever the consumer is doing, which is Starlette writing to a
        # socket, not this run. Per wait, the cancellation can only land on this module's own
        # `await`. The ceiling is the same either way.
        deadline = started + budget
        for completed in asyncio.as_completed(tasks):
            try:
                async with asyncio.timeout(deadline - time.monotonic()):
                    image = await completed
            except TimeoutError:
                # Whatever finished before the deadline has already been yielded and is kept:
                # the budget running out is a shortfall to report, not a reason to throw away
                # good photographs (FR-025a).
                logger.warning(
                    "image run passed its %ds budget with %d of %d delivered; keeping those",
                    budget,
                    delivered,
                    len(tasks),
                )
                break

            if image is not None:
                delivered += 1
                yield image
    finally:
        # A consumer that stops early -- a disconnected seller, a failure upstream -- must not
        # leave provider calls running and billing. `as_completed` does not cancel what it has
        # not awaited, so this does.
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    logger.info(
        "image run finished in %.2fs: requested=%d, delivered=%d, attempted=%d",
        time.monotonic() - started,
        request.scene_count,
        delivered,
        len(tasks),
    )


async def _one_image(
    images: ProductImageLlmPort,
    photos: Sequence[Photo],
    instruction: str,
    kind: ImageKind,
    position: int,
    *,
    normalise: NormaliseFn,
    limiter: asyncio.Semaphore,
) -> GeneratedImage | None:
    """One image, retried once, or `None` if it could not be produced.

    `None` rather than an exception for a failed image, because one image failing is an ordinary
    outcome this feature is specified to survive (FR-025a): raising would make the caller
    responsible for catching per-task exceptions just to carry on, which is the same logic
    written less clearly.

    The per-image timeout wraps each attempt rather than both together. What FR-023 bounds is
    how long a single generation may hang, and a retry is a second generation -- a shared budget
    would let a slow first attempt leave the retry no time to succeed in.
    """
    for attempt in range(1 + IMAGE_RETRIES):
        try:
            async with limiter, asyncio.timeout(PER_IMAGE_TIMEOUT_SECONDS):
                raw = await images.generate_image(photos, instruction, kind, position)
        except TimeoutError:
            logger.warning(
                "image %d (%s) attempt %d timed out after %ds",
                position,
                kind.value,
                attempt + 1,
                PER_IMAGE_TIMEOUT_SECONDS,
            )
            continue
        except ProviderFailure as failure:
            logger.warning(
                "image %d (%s) attempt %d failed: %s",
                position,
                kind.value,
                attempt + 1,
                failure.reason,
            )
            continue

        try:
            normalised = normalise(raw)
        except ImageProviderFailure as failure:
            # Undecodable bytes. Retried like any other provider failure: it is the provider
            # having answered with something that is not a picture.
            logger.warning(
                "image %d (%s) attempt %d could not be read: %s",
                position,
                kind.value,
                attempt + 1,
                failure.reason,
            )
            continue

        if normalised is None:
            # Over the byte ceiling even at the lowest quality. Not retried: the same scene
            # would encode to the same size, so a second attempt is a second cost for the same
            # answer.
            logger.warning(
                "image %d (%s) could not be brought under the byte ceiling; not delivering it",
                position,
                kind.value,
            )
            return None

        return GeneratedImage(
            kind=kind,
            position=position,
            media_type=OUTPUT_MEDIA_TYPE,
            data=normalised,
        )

    logger.warning(
        "image %d (%s) gave up after %d attempts", position, kind.value, 1 + IMAGE_RETRIES
    )
    return None
