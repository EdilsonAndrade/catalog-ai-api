"""The run: two model calls turned into the stream of results the contract promises.

An async generator of `(event name, payload)` pairs, and nothing else. It never formats an SSE
frame, never touches a status code and never names a provider -- the API layer does the first
two and the adapter behind the port does the third. That separation is what makes the contract's
two failure paths implementable: the endpoint can pull the first event, decide the HTTP status
from whether it arrived, and only then open the stream.

Imports `domain` and the port alone; the guard in tests/unit/test_architecture.py keeps it so.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence

from catalog_ai.application.errors import ImageProviderFailure, ProviderFailure
from catalog_ai.application.ports import ProductContentLlmPort
from catalog_ai.domain.product_content import (
    FIRST_RESULT_TIMEOUT_SECONDS,
    MAX_OBJECTIONS,
    MIN_OBJECTIONS,
    TOTAL_RUN_TIMEOUT_SECONDS,
    DescriptionChunk,
    Done,
    EventName,
    EventPayload,
    Objections,
    Photo,
    ProductFacts,
    Titles,
    fit_titles,
)
from catalog_ai.domain.product_image import (
    GeneratedImage,
    GenerationParts,
    ImageEventPayload,
    ImageKind,
    ImageSummary,
    MeasurementOverlay,
    overlay_for,
)

logger = logging.getLogger(__name__)

ImagesFor = Callable[[MeasurementOverlay | None], AsyncIterator[GeneratedImage]]
"""Build the image run, given the measurement figures this run established -- or `None`.

A factory rather than a ready-made generator because the overlay is not knowable when the
caller wires this up: the figures come from the facts call, which happens *inside* this use
case. The API layer supplies the how; this decides the when and hands over the what.
"""

ProductContentEvent = tuple[EventName, EventPayload | ImageEventPayload]
"""One result, named. The API layer renders it; the use case decides what and when.

The payload may be a `GeneratedImage`, which still holds raw bytes: base64 is wire format and is
applied by `api/sse.py`. This layer never encodes anything for transport.
"""


async def generate_product_content(
    llm: ProductContentLlmPort,
    photos: Sequence[Photo],
    note: str,
    *,
    parts: GenerationParts | None = None,
    images: ImagesFor | None = None,
    image_count: int = 0,
) -> AsyncIterator[ProductContentEvent]:
    """Produce a run's results in the contract's fixed order, for the parts that were asked for.

    The order is the agreement, and each step is here for a reason the contract states:

    1. the facts call returns the titles, the dimensions and the objections together, so it is
       made when either the text or the objections are wanted, and skipped entirely when
       neither is (FR-001);
    2. the titles are cut to their marketplace limits and yielded **first**, so the panel can
       show them while the description is still being written (FR-004);
    3. each piece of the description is yielded as the provider produces it (FR-005);
    4. the dimensions and the objections follow, from the facts already in hand;
    5. the images, when any were asked for, follow the text results and precede `done`,
       each yielded as it finishes, closed by a summary of what arrived (contract 1.1 §2.1);
    6. `done` is yielded once, last, and only here -- its arrival is the only signal that the
       run finished (FR-006).

    A part that was switched off produces **no** event rather than an empty one, so a run with
    `text=False` sends no `titles` and no `description` at all. `dimensions` follows the facts
    call rather than the text switch: contract 1.1 §1 scopes `generate_text` to "the titles and
    the description together", so asking only for the objections still yields the dimensions,
    and only a run wanting neither text nor objections omits them.

    `parts` defaults to everything, which is what a request sending no switches means, so an
    omitted argument reproduces contract 1.0 exactly.

    `images` builds the image run and is called once, after the facts, with the measurement
    figures this run established -- or with `None` when it established none, which is what makes
    the measurement image appear only when there is a real size behind it (FR-019). `None` for
    `images` itself means images were not asked for, and then no image event of any kind is
    produced, not even a summary. It is the only signal this generator reads about images:
    `parts.images` is the caller's decision, and passing a factory is that decision made
    concrete.

    A run that wants images but neither the text nor the objections never makes the facts call,
    so it establishes no size and gets no measurement image. That is deliberate: a measurement
    image exists only on top of a measurement the run actually produced.

    `note` is always a `str`: the API layer collapses absent and empty to `""`, because the
    contract says the two are equivalent.

    Raises:
        ProviderFailure: propagated from the port, or raised here when a limit in FR-017 is
            passed or the objection count cannot be got right. Whether it becomes a 502
            response or an `error` event depends only on whether the stream had opened, which
            is the API layer's decision and not this generator's.
    """
    wanted = parts if parts is not None else GenerationParts()
    started = time.monotonic()
    logger.info(
        "product content run starting: photos=%d, bytes=%d, note_length=%d, "
        "text=%s, objections=%s, images=%s",
        len(photos),
        sum(len(photo.data) for photo in photos),
        # The note's *length*, never its text (FR-024). What the seller wrote about their own
        # product is theirs, and a log is read by more people than a response body is.
        len(note),
        wanted.text,
        wanted.objections,
        wanted.images,
    )

    chunks = 0
    facts: ProductFacts | None = None

    try:
        # Skipped outright when neither the text nor the objections are wanted: the cheapest
        # provider call is the one not made, and an images-only run should not pay for one.
        if wanted.needs_facts:
            facts = await _draft_facts(llm, photos, note, started)

            if wanted.text:
                # The only place this feature builds a `Titles`. `fit_titles` is what makes an
                # over-long title impossible to emit: the model's answer is a `DraftTitles`
                # until this has run.
                titles = fit_titles(facts.titles)
                yield EventName.TITLES, titles

                # The description is a second provider call, so switching the text off saves
                # the call rather than merely dropping what it returns.
                async for chunk in _description_within_the_run_budget(
                    llm, photos, note, titles, started
                ):
                    chunks += 1
                    yield EventName.DESCRIPTION, DescriptionChunk(chunk=chunk)

            # Tied to the facts call, not to the text switch: contract 1.1 §1 scopes
            # `generate_text` to the titles and the description, so a run asking only for the
            # objections still reports the dimensions it already has in hand.
            yield EventName.DIMENSIONS, facts.dimensions

            if wanted.objections:
                yield EventName.OBJECTIONS, Objections(items=facts.objections)

        # The images come after the text results and before `done` (contract 1.1 §2.1), so
        # a receiver written against version 1.0 that ignores unknown events observes exactly
        # the sequence it was built for.
        if images is not None:
            overlay = overlay_for(facts.dimensions) if facts is not None else None
            async for event in _image_events(images(overlay), image_count):
                yield event

        yield EventName.DONE, Done()
    except ProviderFailure as failure:
        logger.warning(
            "product content run failed after %.2fs: code=%s, reason=%s",
            time.monotonic() - started,
            failure.code.value,
            failure.reason,
        )
        raise

    logger.info(
        "product content run finished in %.2fs: chunks=%d, dimension_source=%s, objections=%d",
        time.monotonic() - started,
        chunks,
        # "skipped" rather than a missing field: a run that never called for the facts is a
        # different thing from one that called and learned nothing, and the log should say so.
        facts.dimensions.source.value if facts is not None else "skipped",
        len(facts.objections) if facts is not None else 0,
    )


def _remaining(started: float) -> float:
    """Seconds left of the whole run's budget. Negative once it is spent, which expires at once."""
    return TOTAL_RUN_TIMEOUT_SECONDS - (time.monotonic() - started)


async def _draft_facts(
    llm: ProductContentLlmPort,
    photos: Sequence[Photo],
    note: str,
    started: float,
) -> ProductFacts:
    """The facts call under FR-017's first limit, retry included.

    The limit covers the retry rather than each attempt, because what FR-017 bounds is how long
    the seller waits for the titles -- and the seller is waiting for the answer, not for an
    attempt at one.

    Raises:
        ProviderFailure: the provider failed, or the titles did not arrive in time.
    """
    budget = min(float(FIRST_RESULT_TIMEOUT_SECONDS), _remaining(started))
    call_started = time.monotonic()
    try:
        async with asyncio.timeout(budget):
            facts = await _draft_facts_with_a_usable_objection_count(llm, photos, note)
    except TimeoutError as exc:
        raise ProviderFailure(
            f"the facts call did not answer within {FIRST_RESULT_TIMEOUT_SECONDS}s"
        ) from exc

    logger.info("facts call finished in %.2fs", time.monotonic() - call_started)
    return facts


async def _draft_facts_with_a_usable_objection_count(
    llm: ProductContentLlmPort,
    photos: Sequence[Photo],
    note: str,
) -> ProductFacts:
    """The facts call, asked a second time if the objection count is outside 3--5 (FR-016).

    The count is checked here rather than in `ProductFacts`, because a model that answers with
    two objections has not failed in a way a retry cannot fix -- and a validator that raises
    during parsing leaves nothing to retry. `Objections` still enforces the range on the way
    out, so the event itself cannot carry a bad count whatever happens here.

    Out of range in **either** direction is retried. Six objections are asked for again rather
    than trimmed to five: cutting the list would publish an answer the model did not give, and
    the one it dropped might be the one the buyer cared about.

    Exactly one retry. A second bad answer is a provider that is not going to comply, and the
    seller is better served by a failure than by a third wait.

    Raises:
        ProviderFailure: both attempts answered outside the range.
    """
    for attempt in (1, 2):
        facts = await llm.draft_product_facts(photos, note)
        count = len(facts.objections)
        if MIN_OBJECTIONS <= count <= MAX_OBJECTIONS:
            return facts
        logger.warning(
            "facts call attempt %d returned %d objections, outside %d-%d",
            attempt,
            count,
            MIN_OBJECTIONS,
            MAX_OBJECTIONS,
        )

    raise ProviderFailure(
        f"the facts call returned {count} objections on both attempts, outside "
        f"{MIN_OBJECTIONS}-{MAX_OBJECTIONS}"
    )


async def _description_within_the_run_budget(
    llm: ProductContentLlmPort,
    photos: Sequence[Photo],
    note: str,
    titles: Titles,
    started: float,
) -> AsyncIterator[str]:
    """The description stream, with FR-017's overall limit applied to each wait for a piece.

    The budget is checked per piece against a deadline rather than wrapped once around the
    whole run. A single `asyncio.timeout` spanning the outer generator's `yield` statements
    would arm a cancellation that fires while this generator is suspended -- and the task it
    cancels is then whatever the consumer happens to be doing, which is Starlette writing to a
    socket, not this run. Per-piece, the cancellation can only ever land on this module's own
    `await`, which is the only place it means what it says.

    The ceiling is the same either way: no wait for a piece may reach past the run's deadline,
    so a stalled provider is abandoned at `TOTAL_RUN_TIMEOUT_SECONDS` and not later.

    Raises:
        ProviderFailure: the provider failed part-way through, or the run passed its ceiling.
    """
    call_started = time.monotonic()
    pieces = llm.stream_description(photos, note, titles)

    while True:
        try:
            async with asyncio.timeout(_remaining(started)):
                piece = await anext(pieces)
        except StopAsyncIteration:
            break
        except TimeoutError as exc:
            raise ProviderFailure(
                f"the run passed its {TOTAL_RUN_TIMEOUT_SECONDS}s limit while the description "
                "was being written"
            ) from exc
        yield piece

    logger.info("description call finished in %.2fs", time.monotonic() - call_started)


async def _image_events(
    images: AsyncIterator[GeneratedImage],
    requested: int,
) -> AsyncIterator[ProductContentEvent]:
    """Each image as it finishes, then the summary that states what actually arrived.

    The summary is sent whenever at least one image arrived, however few. That is the whole
    reason it exists (FR-025a): without it, a run that produced five of nine would be
    indistinguishable from a run that asked for five, and the seller would never learn that
    four failed.

    None arriving at all is not a shortfall but a failure, and leaves by the other door: the
    contract's failure table gives `image_provider_failed` for exactly that case, and an
    `error` event ends the run without a `done`.

    `measurement_included` is read from what was delivered rather than from what was intended,
    so it cannot claim a measurement image that failed to be produced.
    """
    delivered = 0
    measurement_included = False

    async for image in images:
        delivered += 1
        measurement_included = measurement_included or image.kind is ImageKind.MEASUREMENT
        yield EventName.IMAGE, image

    if delivered == 0 and requested > 0:
        # Nothing at all arrived, which the contract's failure table calls
        # `image_provider_failed`. A summary reading "0 of 3" would be a run that looks
        # successful while having produced nothing the seller asked for -- and `done` would
        # then claim the run finished. The text results already yielded stand: they were sent
        # before this, and the error says so in the seller's own language.
        raise ImageProviderFailure(f"no image could be delivered out of {requested} requested")

    if delivered < requested:
        logger.warning("image run delivered %d of %d requested images", delivered, requested)

    yield (
        EventName.IMAGE_SUMMARY,
        ImageSummary(
            requested=requested,
            delivered=delivered,
            measurement_included=measurement_included,
        ),
    )
