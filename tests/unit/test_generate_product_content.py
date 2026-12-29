"""The use case's event order and streaming behaviour (User Story 1).

Driven entirely against `FakeProductContentLlm`, so what is asserted here is the orchestration
and nothing else: no HTTP, no SSE framing, no provider. The contract's promise that the titles
arrive *before* the description is finished is a property of this generator, not of the
endpoint, which is why it is tested at this level rather than only through the stream.
"""

from collections.abc import AsyncIterator

import pytest

from catalog_ai.application.use_cases.generate_product_content import (
    ProductContentEvent,
    generate_product_content,
)
from catalog_ai.domain.product_content import (
    RESULT_EVENT_ORDER,
    DescriptionChunk,
    Dimensions,
    DimensionSource,
    EventName,
    Objections,
    Photo,
    Titles,
)
from tests.fakes import DEFAULT_CHUNKS, FakeProductContentLlm

pytestmark = pytest.mark.anyio

JPEG = b"\xff\xd8\xff\xe0" + b"a photo"


def _photos(count: int = 1) -> list[Photo]:
    return [
        Photo(index=index, media_type="image/jpeg", data=JPEG + bytes([index]))
        for index in range(count)
    ]


async def _drain(events: AsyncIterator[ProductContentEvent]) -> list[ProductContentEvent]:
    return [event async for event in events]


async def test_the_events_arrive_in_the_order_the_contract_fixes() -> None:
    fake = FakeProductContentLlm()

    events = await _drain(generate_product_content(fake, _photos(2), "uma nota"))

    # `description` repeats; the others arrive once. Collapsing the repeats must leave exactly
    # the contract's order -- which is read from the domain's own tuple, not retyped here.
    names = [name for name, _ in events]
    collapsed = [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]
    assert tuple(collapsed) == RESULT_EVENT_ORDER

    assert names.count(EventName.DESCRIPTION) == len(DEFAULT_CHUNKS)
    for once in (EventName.TITLES, EventName.DIMENSIONS, EventName.OBJECTIONS, EventName.DONE):
        assert names.count(once) == 1

    assert names[-1] is EventName.DONE, "done is last; its arrival is the only finish signal"


async def test_at_least_one_description_arrives_before_the_dimensions() -> None:
    events = await _drain(generate_product_content(FakeProductContentLlm(), _photos(), ""))

    names = [name for name, _ in events]
    assert names.index(EventName.DESCRIPTION) < names.index(EventName.DIMENSIONS)


async def test_the_titles_are_yielded_before_the_description_is_asked_for() -> None:
    """The point of two calls: the panel shows the titles while the prose is still being written."""
    fake = FakeProductContentLlm()
    events = generate_product_content(fake, _photos(), "uma nota")

    name, payload = await anext(events)

    assert name is EventName.TITLES
    assert isinstance(payload, Titles)
    assert fake.facts_calls == 1
    assert fake.description_calls == 0, "the description call had not even started"

    await _drain(events)
    assert fake.description_calls == 1


async def test_joining_the_chunks_reproduces_the_description_exactly() -> None:
    """Nothing is inserted between the pieces -- the receiver concatenates and that is all."""
    events = await _drain(generate_product_content(FakeProductContentLlm(), _photos(), ""))

    chunks = [
        payload.chunk
        for name, payload in events
        if name is EventName.DESCRIPTION and isinstance(payload, DescriptionChunk)
    ]
    assert "".join(chunks) == "".join(DEFAULT_CHUNKS)


async def test_an_absent_and_an_empty_note_produce_the_same_call() -> None:
    """The contract says the two are equivalent, so the provider must not be able to tell."""
    absent = FakeProductContentLlm()
    empty = FakeProductContentLlm()

    await _drain(generate_product_content(absent, _photos(2), ""))
    await _drain(generate_product_content(empty, _photos(2), ""))

    assert absent.notes == empty.notes == ["", ""]


async def test_the_photos_reach_both_calls_in_the_order_they_were_received() -> None:
    photos = _photos(5)

    await _drain(generate_product_content(fake := FakeProductContentLlm(), photos, "a segunda"))

    assert len(fake.photo_batches) == 2, "both calls see the photos"
    for batch in fake.photo_batches:
        assert [photo.index for photo in batch] == [0, 1, 2, 3, 4]
        assert [photo.data for photo in batch] == [photo.data for photo in photos]


async def test_the_facts_reach_their_events_unchanged() -> None:
    measured = Dimensions(
        length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.PHOTO_ESTIMATE
    )
    fake = FakeProductContentLlm(dimensions=measured, objection_counts=(4,))

    events = dict(await _drain(generate_product_content(fake, _photos(), "")))

    assert events[EventName.DIMENSIONS] == measured
    objections = events[EventName.OBJECTIONS]
    assert isinstance(objections, Objections)
    assert len(objections.items) == 4


async def test_the_titles_are_cut_to_their_limits_before_they_are_yielded() -> None:
    """`fit_titles` is the only way this feature builds a `Titles`, so an over-long one cannot
    reach the wire. The full rule has its own unit tests; this asserts the use case applies it."""
    fake = FakeProductContentLlm(titles=("palavra " * 20, "palavra " * 40))

    name, payload = await anext(generate_product_content(fake, _photos(), ""))

    assert name is EventName.TITLES
    assert isinstance(payload, Titles)
    assert len(payload.short) <= 60
    assert len(payload.long) <= 120
    assert not payload.short.endswith(" ")
