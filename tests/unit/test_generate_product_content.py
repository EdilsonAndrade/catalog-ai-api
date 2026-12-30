"""The use case's event order and streaming behaviour (User Story 1).

Driven entirely against `FakeProductContentLlm`, so what is asserted here is the orchestration
and nothing else: no HTTP, no SSE framing, no provider. The contract's promise that the titles
arrive *before* the description is finished is a property of this generator, not of the
endpoint, which is why it is tested at this level rather than only through the stream.
"""

import logging
from collections.abc import AsyncIterator

import pytest
from pydantic import ValidationError

from catalog_ai.application.errors import (
    SAFE_FAILURE_MESSAGE,
    SAFE_IMAGE_FAILURE_MESSAGE,
    ImageProviderFailure,
    ProviderFailure,
)
from catalog_ai.application.use_cases.generate_product_content import (
    ImagesFor,
    ProductContentEvent,
    generate_product_content,
)
from catalog_ai.domain.product_content import (
    LONG_TITLE_LIMIT,
    MAX_OBJECTIONS,
    MIN_OBJECTIONS,
    RESULT_EVENT_ORDER,
    SHORT_TITLE_LIMIT,
    DescriptionChunk,
    Dimensions,
    DimensionSource,
    ErrorCode,
    EventName,
    Objections,
    Photo,
    Titles,
)
from catalog_ai.domain.product_image import (
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    GenerationParts,
    ImageKind,
    ImageSummary,
    MeasurementOverlay,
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


# --------------------------------------------------------------------------------------
# User Story 2: what comes back is publishable. The dimension rules, the objection count,
# and the title limits -- all asserted on what the generator actually emits.
# --------------------------------------------------------------------------------------


class TestTheDimensionRules:
    """FR-012, FR-013: a measurement is reported with where it came from, or not at all."""

    async def test_a_size_stated_in_the_note_is_reported_as_coming_from_the_prompt(self) -> None:
        stated = Dimensions(length_cm=30, width_cm=20, height_cm=12, source=DimensionSource.PROMPT)
        fake = FakeProductContentLlm(dimensions=stated)

        events = dict(await _drain(generate_product_content(fake, _photos(), "30 x 20 x 12 cm")))

        dimensions = events[EventName.DIMENSIONS]
        assert isinstance(dimensions, Dimensions)
        assert dimensions.source is DimensionSource.PROMPT
        assert (dimensions.length_cm, dimensions.width_cm, dimensions.height_cm) == (30, 20, 12)

    async def test_a_size_read_from_a_reference_object_is_reported_as_an_estimate(self) -> None:
        estimated = Dimensions(
            length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.PHOTO_ESTIMATE
        )
        fake = FakeProductContentLlm(dimensions=estimated)

        events = dict(
            await _drain(generate_product_content(fake, _photos(2), "a trena está na segunda foto"))
        )

        dimensions = events[EventName.DIMENSIONS]
        assert isinstance(dimensions, Dimensions)
        assert dimensions.source is DimensionSource.PHOTO_ESTIMATE
        assert all(
            value is not None
            for value in (dimensions.length_cm, dimensions.width_cm, dimensions.height_cm)
        )

    async def test_no_basis_for_a_size_is_reported_as_unknown_with_nothing_filled_in(self) -> None:
        fake = FakeProductContentLlm(dimensions=Dimensions(source=DimensionSource.UNKNOWN))

        events = dict(await _drain(generate_product_content(fake, _photos(), "")))

        dimensions = events[EventName.DIMENSIONS]
        assert isinstance(dimensions, Dimensions)
        assert dimensions.source is DimensionSource.UNKNOWN
        measurements = (dimensions.length_cm, dimensions.width_cm, dimensions.height_cm)
        assert measurements == (None, None, None)

    def test_a_partly_known_measurement_is_emitted_as_the_part_that_is_known(self) -> None:
        """Amended 2026-12-29: the one dimension the seller gave reaches the panel.

        Previously this type refused to exist, so a note reading "20cm de altura" was emitted
        as `unknown` with three nulls -- while the description in the same run quoted the 20 cm
        back. Throwing away a measurement the seller typed was never the safe side of "never
        invent a measurement".
        """
        dimensions = Dimensions(height_cm=20, source=DimensionSource.PROMPT)

        assert (dimensions.length_cm, dimensions.width_cm) == (None, None)
        assert dimensions.height_cm == 20
        assert dimensions.established is True

    def test_what_remains_impossible_is_a_size_claimed_out_of_nothing(self) -> None:
        """The two shapes that would be a lie are still unreachable, not merely unlikely."""
        # A source that claims to know, knowing nothing.
        with pytest.raises(ValidationError):
            Dimensions(source=DimensionSource.PHOTO_ESTIMATE)

        # And `unknown` that nonetheless reports a figure.
        with pytest.raises(ValidationError):
            Dimensions(length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.UNKNOWN)


class TestTheObjectionCount:
    """FR-015, FR-016: three to five, retried once, then the run fails."""

    async def test_a_valid_count_is_answered_in_one_call(self) -> None:
        for count in (MIN_OBJECTIONS, 4, MAX_OBJECTIONS):
            fake = FakeProductContentLlm(objection_counts=(count,))

            events = dict(await _drain(generate_product_content(fake, _photos(), "")))

            objections = events[EventName.OBJECTIONS]
            assert isinstance(objections, Objections)
            assert len(objections.items) == count
            assert fake.facts_calls == 1, f"a valid {count} must not be retried"

    async def test_too_few_objections_are_asked_for_again_and_the_second_answer_is_used(
        self,
    ) -> None:
        fake = FakeProductContentLlm(objection_counts=(2, 4))

        events = dict(await _drain(generate_product_content(fake, _photos(), "")))

        objections = events[EventName.OBJECTIONS]
        assert isinstance(objections, Objections)
        assert len(objections.items) == 4
        assert fake.facts_calls == 2, "exactly one retry -- not none, and not two"

    async def test_too_many_objections_are_asked_for_again_and_never_trimmed(self) -> None:
        """Trimming to five would publish an answer the model did not give."""
        fake = FakeProductContentLlm(objection_counts=(6, 3))

        events = dict(await _drain(generate_product_content(fake, _photos(), "")))

        objections = events[EventName.OBJECTIONS]
        assert isinstance(objections, Objections)
        assert len(objections.items) == 3
        assert fake.facts_calls == 2

    @pytest.mark.parametrize("count", [2, 6])
    async def test_two_bad_answers_in_a_row_end_the_run_with_nothing_half_sent(
        self, count: int
    ) -> None:
        """The retry is once. A second bad answer is a provider failure, not a third attempt."""
        fake = FakeProductContentLlm(objection_counts=(count,))

        collected: list[ProductContentEvent] = []
        with pytest.raises(ProviderFailure):
            async for event in generate_product_content(fake, _photos(), ""):
                collected.append(event)

        assert fake.facts_calls == 2, "tried twice, then gave up"
        names = [name for name, _ in collected]
        assert EventName.OBJECTIONS not in names
        assert EventName.DONE not in names, "a failed run never claims to have finished"

    async def test_the_failure_says_nothing_the_seller_should_not_read(self) -> None:
        fake = FakeProductContentLlm(objection_counts=(2,))

        with pytest.raises(ProviderFailure) as raised:
            await _drain(generate_product_content(fake, _photos(), ""))

        assert str(raised.value) == SAFE_FAILURE_MESSAGE
        assert raised.value.code is ErrorCode.PROVIDER_FAILED
        # The engineer's half still says what happened, for the log.
        assert "2" in raised.value.reason


class TestTheTitleLimits:
    """FR-010, FR-011: the emitted titles are within 60/120 and end on a whole word."""

    async def test_titles_well_over_their_limits_are_cut_to_fit(self) -> None:
        """T029's case: a 95-character short title and a 200-character long one."""
        short = (
            "Suporte de headset impresso em 3D preto fosco com base antiderrapante "
            "larga e encaixe universal"
        )
        long = (
            "Suporte de headset em impressão 3D preto fosco com base antiderrapante larga, "
            "encaixe universal aberto para fones gamer e de estúdio, acabamento liso sem "
            "cantos vivos e apoio arredondado para os arcos"
        )
        assert len(short) == 95, "the case is only meaningful if the input really is over 60"
        assert len(long) == 200

        fake = FakeProductContentLlm(titles=(short, long))

        name, payload = await anext(generate_product_content(fake, _photos(), ""))

        assert name is EventName.TITLES
        assert isinstance(payload, Titles)
        assert len(payload.short) <= SHORT_TITLE_LIMIT
        assert len(payload.long) <= LONG_TITLE_LIMIT

        # Cut at a word boundary: every word kept is a whole word from the original.
        assert short.startswith(payload.short)
        assert long.startswith(payload.long)
        assert short[len(payload.short) : len(payload.short) + 1] in ("", " ")
        assert long[len(payload.long) : len(payload.long) + 1] in ("", " ")

    async def test_an_emitted_title_is_never_empty_however_the_model_answered(self) -> None:
        """One unbroken word is cut hard rather than emptied -- `Titles` refuses an empty one."""
        fake = FakeProductContentLlm(titles=("a" * 90, "b" * 200))

        name, payload = await anext(generate_product_content(fake, _photos(), ""))

        assert name is EventName.TITLES
        assert isinstance(payload, Titles)
        assert len(payload.short) == SHORT_TITLE_LIMIT
        assert len(payload.long) == LONG_TITLE_LIMIT


# --------------------------------------------------------------------------------------
# User Story 4: nothing spins forever, and nothing lies about having finished.
# --------------------------------------------------------------------------------------

USE_CASE = "catalog_ai.application.use_cases.generate_product_content"


@pytest.fixture
def impatient(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both of FR-017's limits, in milliseconds instead of minutes.

    Patched on the use case's own module, which is where the names it reads actually live.
    A test that waited the real 30 and 120 seconds would be a test nobody runs.
    """
    monkeypatch.setattr(f"{USE_CASE}.FIRST_RESULT_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(f"{USE_CASE}.TOTAL_RUN_TIMEOUT_SECONDS", 0.05)


class TestTheRunIsAbandonedWhenItStalls:
    """FR-017: a provider that stops answering must not hold the seller indefinitely."""

    async def test_a_stalled_facts_call_fails_before_a_single_event_is_yielded(
        self, impatient: None
    ) -> None:
        """Pre-stream: the endpoint can still turn this into a 502 with no stream at all."""
        fake = FakeProductContentLlm(stall_facts_seconds=5)

        collected: list[ProductContentEvent] = []
        with pytest.raises(ProviderFailure) as raised:
            async for event in generate_product_content(fake, _photos(), ""):
                collected.append(event)

        assert collected == [], "nothing had been emitted, so nothing has to be taken back"
        assert raised.value.code is ErrorCode.PROVIDER_FAILED
        assert str(raised.value) == SAFE_FAILURE_MESSAGE
        assert fake.description_calls == 0, "the second call was never started"

    async def test_a_stalled_description_fails_after_the_titles_have_gone_out(
        self, impatient: None
    ) -> None:
        """Mid-stream: the titles are already with the seller, so this becomes an `error` event.

        The event itself is the API layer's doing -- see
        `test_a_failure_after_two_chunks_arrives_as_an_error_event_and_ends_the_run` in
        tests/integration/test_product_content_endpoint.py. What is asserted here is the half
        this generator owns: the titles got out, and then the run gave up.
        """
        fake = FakeProductContentLlm(stall_description_seconds=5)

        collected: list[ProductContentEvent] = []
        with pytest.raises(ProviderFailure) as raised:
            async for event in generate_product_content(fake, _photos(), ""):
                collected.append(event)

        names = [name for name, _ in collected]
        assert names == [EventName.TITLES], "the titles made it out before the stall"
        assert EventName.DONE not in names
        assert str(raised.value) == SAFE_FAILURE_MESSAGE
        assert "limit" in raised.value.reason

    async def test_the_limits_do_not_fire_on_a_run_that_answers_promptly(
        self, impatient: None
    ) -> None:
        """The guard above only means something if it leaves a working run alone."""
        events = await _drain(generate_product_content(FakeProductContentLlm(), _photos(), ""))

        assert [name for name, _ in events][-1] is EventName.DONE


class TestWhatTheRunWritesToTheLog:
    """FR-024: enough to trace a run, and nothing that belongs to the seller."""

    SECRET_NOTE = "Comprei de um fornecedor em Sao Paulo por R$ 42, nao conte para ninguem"

    async def test_a_successful_run_logs_its_summary(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake = FakeProductContentLlm(
            dimensions=Dimensions(
                length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.PHOTO_ESTIMATE
            ),
            objection_counts=(4,),
        )

        with caplog.at_level(logging.INFO, logger=USE_CASE):
            await _drain(generate_product_content(fake, _photos(2), "uma nota"))

        log = "\n".join(record.getMessage() for record in caplog.records)
        assert "photos=2" in log
        assert "bytes=" in log
        assert "note_length=8" in log
        assert "dimension_source=photo_estimate" in log
        assert "objections=4" in log
        assert "finished" in log

    async def test_the_note_the_seller_wrote_never_reaches_a_log_record(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Its length is operational; its text is the seller's own business."""
        with caplog.at_level(logging.DEBUG):
            events = generate_product_content(FakeProductContentLlm(), _photos(), self.SECRET_NOTE)
            await _drain(events)

        for record in caplog.records:
            assert self.SECRET_NOTE not in record.getMessage()
            assert "fornecedor" not in record.getMessage()

        log = "\n".join(record.getMessage() for record in caplog.records)
        assert f"note_length={len(self.SECRET_NOTE)}" in log

    async def test_a_failure_logs_its_code_and_the_providers_reason(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The engineer's half is written down -- it is the only place it is allowed to be."""
        fake = FakeProductContentLlm(fail_before_facts=True)

        with (
            caplog.at_level(logging.WARNING, logger=USE_CASE),
            pytest.raises(ProviderFailure),
        ):
            await _drain(generate_product_content(fake, _photos(), ""))

        log = "\n".join(record.getMessage() for record in caplog.records)
        assert f"code={ErrorCode.PROVIDER_FAILED.value}" in log
        assert "api.anthropic.com" in log, "the reason is for the log, and reaches it"

    async def test_a_retried_objection_count_is_visible_in_the_log(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        retried = FakeProductContentLlm(objection_counts=(2, 4))

        with caplog.at_level(logging.WARNING, logger=USE_CASE):
            await _drain(generate_product_content(retried, _photos(), ""))

        log = "\n".join(record.getMessage() for record in caplog.records)
        assert "attempt 1 returned 2 objections" in log


class TestTheImagesInTheRun:
    """EDI-160: the images were added without disturbing what was already agreed.

    The compatibility promise of contract 1.1 is the thing under test here: a receiver written
    against 1.0 that ignores unknown events must still see exactly the 1.0 sequence. Everything
    else about the images -- how they are produced, retried and normalised -- belongs to
    `generate_product_images` and is tested there.
    """

    @staticmethod
    def _images(*kinds: ImageKind) -> ImagesFor:
        """A stand-in image run, shaped like the factory the use case now calls.

        It takes the overlay and ignores it: what this class tests is where the image events
        land in the stream, not how the measurement image is produced.
        """

        async def _run(_overlay: MeasurementOverlay | None) -> AsyncIterator[GeneratedImage]:
            for position, kind in enumerate(kinds):
                yield GeneratedImage(
                    kind=kind,
                    position=position,
                    media_type=OUTPUT_MEDIA_TYPE,
                    data=b"\xff\xd8\xff-jpeg",
                )

        return _run

    @staticmethod
    def _overlays_seen(seen: list[MeasurementOverlay | None]) -> ImagesFor:
        """Records the overlay the use case passed, so the FR-019 link can be asserted."""

        async def _run(overlay: MeasurementOverlay | None) -> AsyncIterator[GeneratedImage]:
            seen.append(overlay)
            # One image, because delivering none is now a failure rather than an empty set.
            yield GeneratedImage(
                kind=ImageKind.SCENE,
                position=0,
                media_type=OUTPUT_MEDIA_TYPE,
                data=b"\xff\xd8\xff-jpeg",
            )

        return _run

    async def test_no_image_event_at_all_when_images_were_not_asked_for(self) -> None:
        """The default path, and the one every existing storefront call takes."""
        events = await _drain(generate_product_content(FakeProductContentLlm(), _photos(), ""))

        names = [name for name, _ in events]
        assert EventName.IMAGE not in names
        assert EventName.IMAGE_SUMMARY not in names

    async def test_the_images_sit_between_the_objections_and_done(self) -> None:
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE, ImageKind.SCENE, ImageKind.SCENE),
                image_count=3,
            )
        )

        names = [name for name, _ in events]
        assert names.count(EventName.IMAGE) == 3
        assert names.index(EventName.IMAGE) > names.index(EventName.OBJECTIONS)
        assert names[-1] is EventName.DONE
        assert names[-2] is EventName.IMAGE_SUMMARY

    async def test_dropping_the_image_events_leaves_the_version_1_0_sequence(self) -> None:
        """Stated as the identity it is: this is what "a 1.0 receiver keeps working" means."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE, ImageKind.SCENE, ImageKind.SCENE),
                image_count=3,
            )
        )

        names = [
            name for name, _ in events if name not in {EventName.IMAGE, EventName.IMAGE_SUMMARY}
        ]
        collapsed = [
            name for index, name in enumerate(names) if index == 0 or names[index - 1] != name
        ]
        assert tuple(collapsed) == RESULT_EVENT_ORDER

    async def test_the_summary_states_a_full_set(self) -> None:
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE, ImageKind.SCENE, ImageKind.SCENE),
                image_count=3,
            )
        )

        summary = next(payload for name, payload in events if name is EventName.IMAGE_SUMMARY)
        assert isinstance(summary, ImageSummary)
        assert (summary.requested, summary.delivered, summary.measurement_included) == (
            3,
            3,
            False,
        )

    async def test_a_short_set_is_stated_rather_than_returned_silently(self) -> None:
        """FR-025a. Without the summary, five of nine looks exactly like a request for five."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE, ImageKind.SCENE),
                image_count=3,
            )
        )

        summary = next(payload for name, payload in events if name is EventName.IMAGE_SUMMARY)
        assert isinstance(summary, ImageSummary)
        assert (summary.requested, summary.delivered) == (3, 2)

    async def test_no_image_arriving_at_all_is_a_failure_not_an_empty_summary(self) -> None:
        """The contract's failure table: `image_provider_failed` is "no image could be
        delivered".

        A summary reading "0 of 3" followed by `done` would describe a finished, successful run
        that produced nothing the seller asked for. The text already yielded is untouched --
        it was sent before this, and that is the whole point of the separate code.
        """
        events: list[ProductContentEvent] = []

        with pytest.raises(ImageProviderFailure) as caught:
            async for event in generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(),
                image_count=3,
            ):
                events.append(event)

        assert caught.value.code is ErrorCode.IMAGE_PROVIDER_FAILED
        # The seller's message says the text survived; the reason stays in the log.
        assert caught.value.message == SAFE_IMAGE_FAILURE_MESSAGE
        assert "3" in caught.value.reason

        names = [name for name, _ in events]
        # Every text result still arrived, and nothing claimed the run finished.
        assert names.count(EventName.TITLES) == 1
        assert EventName.DESCRIPTION in names
        assert EventName.OBJECTIONS in names
        assert EventName.IMAGE_SUMMARY not in names
        assert EventName.DONE not in names

    async def test_a_partial_set_is_a_shortfall_and_not_a_failure(self) -> None:
        """FR-025a: good photographs are never discarded because a sibling failed."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE),
                image_count=3,
            )
        )

        names = [name for name, _ in events]
        assert names.count(EventName.IMAGE) == 1
        summary = next(payload for name, payload in events if name is EventName.IMAGE_SUMMARY)
        assert isinstance(summary, ImageSummary)
        assert (summary.requested, summary.delivered) == (3, 1)
        assert names[-1] is EventName.DONE

    async def test_the_summary_reports_a_measurement_image_only_when_one_arrived(self) -> None:
        """Read from what was delivered, so it cannot claim one that failed to be produced."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE, ImageKind.SCENE, ImageKind.MEASUREMENT),
                image_count=2,
            )
        )

        summary = next(payload for name, payload in events if name is EventName.IMAGE_SUMMARY)
        assert isinstance(summary, ImageSummary)
        assert summary.measurement_included is True
        # Two scenes were asked for and the measurement image rode on top: 3 delivered, which is
        # the one case where `delivered` may legitimately exceed `requested`.
        assert (summary.requested, summary.delivered) == (2, 3)

    async def test_the_overlay_handed_over_is_the_one_this_run_established(self) -> None:
        """FR-019 and FR-041, as a link rather than a coincidence.

        The figures the measurement image will draw come from the same `Dimensions` the
        `dimensions` event carries, because this is the only place either is read.
        """
        seen: list[MeasurementOverlay | None] = []
        fake = FakeProductContentLlm(
            dimensions=Dimensions(
                length_cm=10, width_cm=15, height_cm=20, source=DimensionSource.PROMPT
            )
        )

        await _drain(
            generate_product_content(
                fake, _photos(), "", images=self._overlays_seen(seen), image_count=1
            )
        )

        assert len(seen) == 1
        overlay = seen[0]
        assert overlay is not None
        assert (overlay.width_label, overlay.height_label, overlay.depth_label) == (
            "15 cm",
            "20 cm",
            "10 cm",
        )

    async def test_an_unknown_size_hands_over_no_overlay_at_all(self) -> None:
        """FR-021: no size established, so nothing for a measurement image to be built from."""
        seen: list[MeasurementOverlay | None] = []

        await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._overlays_seen(seen),
                image_count=1,
            )
        )

        assert seen == [None]

    async def test_a_height_alone_still_hands_over_an_overlay(self) -> None:
        """The 2026-12-29 amendment, end of the chain: one dimension is enough to draw."""
        seen: list[MeasurementOverlay | None] = []
        fake = FakeProductContentLlm(
            dimensions=Dimensions(height_cm=20, source=DimensionSource.PROMPT)
        )

        await _drain(
            generate_product_content(
                fake, _photos(), "", images=self._overlays_seen(seen), image_count=1
            )
        )

        assert seen[0] is not None
        assert seen[0].height_label == "20 cm"
        assert seen[0].width_label is None

    async def test_an_images_only_run_hands_over_no_overlay(self) -> None:
        """No facts call means no size established, so no measurement image. Deliberate."""
        seen: list[MeasurementOverlay | None] = []

        await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                parts=GenerationParts(text=False, objections=False),
                images=self._overlays_seen(seen),
                image_count=1,
            )
        )

        assert seen == [None]

    async def test_the_images_carry_raw_bytes_for_the_api_layer_to_encode(self) -> None:
        """This layer never base64-encodes: transport belongs to `api/sse.py`."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(),
                _photos(),
                "",
                images=self._images(ImageKind.SCENE),
                image_count=1,
            )
        )

        image = next(payload for name, payload in events if name is EventName.IMAGE)
        assert isinstance(image, GeneratedImage)
        assert image.data == b"\xff\xd8\xff-jpeg"


class TestEachPartCanBeSwitchedOff:
    """T021: a part that was not asked for produces nothing and costs nothing.

    "Costs nothing" is the half that matters and the half a test can get wrong: asserting only
    that an event is absent would pass against a run that made the provider call and threw the
    answer away. Every test here checks the call count as well as the events.
    """

    @staticmethod
    def _one_scene() -> ImagesFor:
        async def _run(_overlay: MeasurementOverlay | None) -> AsyncIterator[GeneratedImage]:
            yield GeneratedImage(
                kind=ImageKind.SCENE,
                position=0,
                media_type=OUTPUT_MEDIA_TYPE,
                data=b"\xff\xd8\xff-jpeg",
            )

        return _run

    async def test_with_the_text_off_no_titles_and_no_description_are_yielded(self) -> None:
        fake = FakeProductContentLlm()

        events = await _drain(
            generate_product_content(
                fake, _photos(), "", parts=GenerationParts(text=False, images=False)
            )
        )
        names = [name for name, _ in events]

        assert EventName.TITLES not in names
        assert EventName.DESCRIPTION not in names
        # The description is its own provider call, so switching the text off has to save the
        # call rather than discard its output.
        assert fake.description_calls == 0

    async def test_with_the_text_off_the_facts_call_still_runs_for_the_objections(self) -> None:
        """FR-001: the parts are independent, and the objections come from the facts call."""
        fake = FakeProductContentLlm()

        events = await _drain(
            generate_product_content(
                fake, _photos(), "", parts=GenerationParts(text=False, images=False)
            )
        )
        names = [name for name, _ in events]

        assert fake.facts_calls == 1
        assert EventName.OBJECTIONS in names
        # `dimensions` follows the facts call rather than the text switch: contract 1.1 §1
        # scopes `generate_text` to the titles and the description together.
        assert names == [EventName.DIMENSIONS, EventName.OBJECTIONS, EventName.DONE]

    async def test_with_the_objections_off_the_text_still_arrives(self) -> None:
        fake = FakeProductContentLlm()

        events = await _drain(
            generate_product_content(
                fake, _photos(), "", parts=GenerationParts(objections=False, images=False)
            )
        )
        names = [name for name, _ in events]

        assert EventName.OBJECTIONS not in names
        assert names[0] is EventName.TITLES
        assert EventName.DESCRIPTION in names
        assert names[-1] is EventName.DONE

    async def test_with_both_text_and_objections_off_no_text_call_is_made_at_all(self) -> None:
        """The images-only run: the text provider is never touched, so it is never billed."""
        fake = FakeProductContentLlm()

        events = await _drain(
            generate_product_content(
                fake,
                _photos(),
                "",
                parts=GenerationParts(text=False, objections=False),
                images=self._one_scene(),
                image_count=1,
            )
        )
        names = [name for name, _ in events]

        assert fake.calls == [], "an images-only run must not call the text provider"
        assert names == [
            EventName.IMAGE,
            EventName.IMAGE_SUMMARY,
            EventName.DONE,
        ]

    async def test_with_the_images_off_no_image_event_of_any_kind_is_produced(self) -> None:
        """Not even the summary: a run that never asked has nothing to report a shortfall on."""
        events = await _drain(
            generate_product_content(
                FakeProductContentLlm(), _photos(), "", parts=GenerationParts(images=False)
            )
        )
        names = [name for name, _ in events]

        assert EventName.IMAGE not in names
        assert EventName.IMAGE_SUMMARY not in names

        collapsed = [
            name for index, name in enumerate(names) if index == 0 or names[index - 1] != name
        ]
        assert collapsed == list(RESULT_EVENT_ORDER)

    async def test_omitting_the_parts_reproduces_contract_1_0_exactly(self) -> None:
        """The compatibility promise at this layer: no `parts` means every part."""
        with_default = await _drain(
            generate_product_content(FakeProductContentLlm(), _photos(), "")
        )
        with_everything = await _drain(
            generate_product_content(
                FakeProductContentLlm(), _photos(), "", parts=GenerationParts()
            )
        )

        assert [name for name, _ in with_default] == [name for name, _ in with_everything]

    async def test_a_run_that_asks_for_nothing_cannot_be_constructed(self) -> None:
        """FR-002 is structural: the refusal happens before this use case is ever reached."""
        with pytest.raises(ValidationError):
            GenerationParts(images=False, text=False, objections=False)
