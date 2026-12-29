"""The run: two model calls turned into the stream of results the contract promises.

An async generator of `(event name, payload)` pairs, and nothing else. It never formats an SSE
frame, never touches a status code and never names a provider -- the API layer does the first
two and the adapter behind the port does the third. That separation is what makes the contract's
two failure paths implementable: the endpoint can pull the first event, decide the HTTP status
from whether it arrived, and only then open the stream.

Imports `domain` and the port alone; the guard in tests/unit/test_architecture.py keeps it so.
"""

import logging
from collections.abc import AsyncIterator, Sequence

from catalog_ai.application.ports import ProductContentLlmPort
from catalog_ai.domain.product_content import (
    DescriptionChunk,
    Done,
    EventName,
    EventPayload,
    Objections,
    Photo,
    fit_titles,
)

logger = logging.getLogger(__name__)

ProductContentEvent = tuple[EventName, EventPayload]
"""One result, named. The API layer renders it; the use case decides what and when."""


async def generate_product_content(
    llm: ProductContentLlmPort,
    photos: Sequence[Photo],
    note: str,
) -> AsyncIterator[ProductContentEvent]:
    """Produce a run's results in the contract's fixed order.

    The order is the agreement, and each step is here for a reason the contract states:

    1. the facts call returns the titles, the dimensions and the objections together;
    2. the titles are cut to their marketplace limits and yielded **first**, so the panel can
       show them while the description is still being written (FR-004);
    3. each piece of the description is yielded as the provider produces it (FR-005);
    4. the dimensions and the objections follow, from the facts already in hand;
    5. `done` is yielded once, last, and only here -- its arrival is the only signal that the
       run finished (FR-006).

    `note` is always a `str`: the API layer collapses absent and empty to `""`, because the
    contract says the two are equivalent.

    Raises:
        ProviderFailure: propagated from the port. Whether it becomes a 502 response or an
            `error` event depends only on whether the stream had opened, which is the API
            layer's decision and not this generator's.
    """
    logger.info("product content run starting: photos=%d, note_length=%d", len(photos), len(note))

    facts = await llm.draft_product_facts(photos, note)

    # The only place this feature builds a `Titles`. `fit_titles` is what makes an over-long
    # title impossible to emit: the model's answer is a `DraftTitles` until this has run.
    titles = fit_titles(facts.titles)
    yield EventName.TITLES, titles

    async for chunk in llm.stream_description(photos, note, titles):
        yield EventName.DESCRIPTION, DescriptionChunk(chunk=chunk)

    yield EventName.DIMENSIONS, facts.dimensions
    yield EventName.OBJECTIONS, Objections(items=facts.objections)
    yield EventName.DONE, Done()
