"""The rules the product content shapes enforce.

These are the business rules of the contract, so they get tests (Principle II). Plain field
declarations do not; what is tested here is the behaviour that can go wrong silently —
a title over a marketplace limit, an objection list outside its range, and above all a
dimension set that invents measurements it does not have.
"""

import pytest
from pydantic import ValidationError

from catalog_ai.domain.product_content import (
    ACCEPTED_PHOTO_MEDIA_TYPES,
    FULL_RESULT_EVENT_ORDER,
    LONG_TITLE_LIMIT,
    MAX_PHOTO_BYTES,
    MAX_PHOTOS,
    PAYLOAD_BY_EVENT,
    RESULT_EVENT_ORDER,
    SHORT_TITLE_LIMIT,
    STATUS_BY_ERROR_CODE,
    Dimensions,
    DimensionSource,
    DraftTitles,
    ErrorCode,
    EventName,
    Objection,
    Objections,
    ProductContentError,
    RequestRejected,
    Titles,
    fit_title,
    fit_titles,
    sniff_media_type,
    validate_photos,
)
from catalog_ai.domain.product_image import PAYLOAD_BY_EVENT_WITH_IMAGES


def _objection(n: int = 1) -> dict[str, str]:
    return {"objection": f"Dúvida {n}?", "answer": f"Resposta {n}."}


class TestTitleLimits:
    """TR-1, TR-2: both titles present, counted in characters rather than bytes."""

    def test_titles_at_their_limits_are_accepted(self) -> None:
        titles = Titles(short="a" * SHORT_TITLE_LIMIT, long="b" * LONG_TITLE_LIMIT)

        assert len(titles.short) == 60
        assert len(titles.long) == 120

    def test_short_title_over_sixty_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="short"):
            Titles(short="a" * (SHORT_TITLE_LIMIT + 1), long="ok")

    def test_long_title_over_one_hundred_and_twenty_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="long"):
            Titles(short="ok", long="b" * (LONG_TITLE_LIMIT + 1))

    def test_accented_portuguese_counts_characters_not_bytes(self) -> None:
        """ "ç" and "ã" are two bytes each in UTF-8. Counting bytes would reject this title
        at 60 characters, which is exactly the limit the marketplace allows."""
        accented = "ç" * SHORT_TITLE_LIMIT

        titles = Titles(short=accented, long="ok")

        assert len(titles.short) == 60
        assert len(accented.encode("utf-8")) == 120  # the byte count that must NOT be used

    def test_empty_title_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Titles(short="", long="ok")


class TestObjectionRange:
    """OR-1, OR-2: three to five objections, each with a non-empty answer."""

    @pytest.mark.parametrize("count", [3, 4, 5])
    def test_three_to_five_objections_are_accepted(self, count: int) -> None:
        objections = Objections(items=[_objection(i) for i in range(count)])

        assert len(objections.items) == count

    @pytest.mark.parametrize("count", [0, 1, 2, 6, 7])
    def test_counts_outside_three_to_five_are_rejected(self, count: int) -> None:
        with pytest.raises(ValidationError, match="items"):
            Objections(items=[_objection(i) for i in range(count)])

    def test_empty_objection_text_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Objection(objection="", answer="Resposta.")

    def test_empty_answer_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Objection(objection="Dúvida?", answer="")


class TestDimensionsNeverInvented:
    """MR-2, MR-3: the coupling between the measurements and their origin.

    This is the rule the whole feature leans on. A model that returns a plausible-looking
    size it never established is worse than one that admits it does not know, because the
    seller ships a box that does not fit.
    """

    @pytest.mark.parametrize("source", [DimensionSource.PROMPT, DimensionSource.PHOTO_ESTIMATE])
    def test_a_known_source_with_all_three_measurements_is_accepted(
        self, source: DimensionSource
    ) -> None:
        dimensions = Dimensions(length_cm=20, width_cm=15, height_cm=10, source=source)

        assert dimensions.source is source
        assert dimensions.length_cm == 20

    def test_unknown_with_no_measurements_is_accepted(self) -> None:
        dimensions = Dimensions(source=DimensionSource.UNKNOWN)

        assert dimensions.length_cm is None
        assert dimensions.width_cm is None
        assert dimensions.height_cm is None

    @pytest.mark.parametrize("field", ["length_cm", "width_cm", "height_cm"])
    def test_unknown_carrying_any_measurement_is_rejected(self, field: str) -> None:
        """An "unknown" size that still reports a number is the invented dimension the
        contract forbids."""
        with pytest.raises(ValidationError, match="null"):
            Dimensions(source=DimensionSource.UNKNOWN, **{field: 10})

    @pytest.mark.parametrize("known", ["length_cm", "width_cm", "height_cm"])
    def test_a_known_source_with_only_one_measurement_is_accepted(self, known: str) -> None:
        """Amended 2026-12-29: a part of the size is reported as that part.

        The case that drove this: a note reading "este produto tem 20cm de altura". The old
        rule turned that into no size at all, while the description written in the same run
        quoted the 20 cm back to the seller.
        """
        dimensions = Dimensions(source=DimensionSource.PROMPT, **{known: 20})

        assert getattr(dimensions, known) == 20
        absent = {"length_cm", "width_cm", "height_cm"} - {known}
        assert all(getattr(dimensions, field) is None for field in absent)
        assert dimensions.established is True

    @pytest.mark.parametrize("missing", ["length_cm", "width_cm", "height_cm"])
    def test_a_known_source_missing_one_measurement_is_accepted(self, missing: str) -> None:
        values: dict[str, float] = {"length_cm": 20, "width_cm": 15, "height_cm": 10}
        del values[missing]

        dimensions = Dimensions(source=DimensionSource.PROMPT, **values)

        assert getattr(dimensions, missing) is None
        assert dimensions.established is True

    @pytest.mark.parametrize("source", [DimensionSource.PROMPT, DimensionSource.PHOTO_ESTIMATE])
    def test_a_known_source_with_no_measurement_at_all_is_rejected(
        self, source: DimensionSource
    ) -> None:
        """Still structural: claiming a source while knowing nothing is the invented size."""
        with pytest.raises(ValidationError, match="at least one"):
            Dimensions(source=source)

    def test_unknown_is_the_only_way_to_report_no_size(self) -> None:
        """So a receiver can read `established` instead of checking three fields."""
        assert Dimensions(source=DimensionSource.UNKNOWN).established is False

    @pytest.mark.parametrize("field", ["length_cm", "width_cm", "height_cm"])
    def test_a_zero_or_negative_measurement_is_rejected(self, field: str) -> None:
        values: dict[str, float] = {"length_cm": 20, "width_cm": 15, "height_cm": 10}
        values[field] = 0

        with pytest.raises(ValidationError):
            Dimensions(source=DimensionSource.PROMPT, **values)


class TestProductContentError:
    """The failure shape, on both delivery paths (ER-1..ER-3)."""

    @pytest.mark.parametrize("code", list(ErrorCode))
    def test_every_code_parses_without_a_status(self, code: ErrorCode) -> None:
        """The pre-stream path carries no status in the body; the status line has it."""
        error = ProductContentError(code=code, message="Algo deu errado.")

        assert error.code is code
        assert error.status is None
        assert error.photo_index is None

    def test_the_mid_stream_variant_carries_its_status(self) -> None:
        error = ProductContentError(
            code=ErrorCode.PROVIDER_FAILED, message="A geração falhou.", status=502
        )

        assert error.status == 502

    def test_photo_index_identifies_the_offending_photo(self) -> None:
        error = ProductContentError(
            code=ErrorCode.PHOTO_TOO_LARGE, message="A foto 3 passa de 5 MB.", photo_index=2
        )

        assert error.photo_index == 2

    def test_a_negative_photo_index_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ProductContentError(code=ErrorCode.NO_PHOTO, message="Sem foto.", photo_index=-1)

    def test_an_empty_message_is_rejected(self) -> None:
        """A failure the seller cannot read is the failure mode this feature exists to avoid."""
        with pytest.raises(ValidationError):
            ProductContentError(code=ErrorCode.NO_PHOTO, message="")

    def test_every_code_maps_to_the_status_the_contract_states(self) -> None:
        assert STATUS_BY_ERROR_CODE == {
            ErrorCode.NO_PHOTO: 400,
            ErrorCode.TOO_MANY_PHOTOS: 400,
            ErrorCode.UNSUPPORTED_FORMAT: 400,
            ErrorCode.PHOTO_TOO_LARGE: 413,
            ErrorCode.PROVIDER_FAILED: 502,
            # EDI-160, contract version 1.1.
            ErrorCode.INVALID_IMAGE_COUNT: 400,
            ErrorCode.NOTHING_REQUESTED: 400,
            ErrorCode.IMAGE_PROVIDER_FAILED: 502,
        }

    def test_no_code_is_left_without_a_status(self) -> None:
        """A code added without a status would raise a KeyError while building the refusal —
        at the moment of failing, which is the worst possible time to fail differently."""
        assert set(STATUS_BY_ERROR_CODE) == set(ErrorCode)

    def test_an_image_failure_is_a_distinct_code_from_a_text_failure(self) -> None:
        """FR-026: the panel must be able to say the *images* failed while the text is good.

        Both are 502s, so only the code distinguishes them — which is why they are two codes
        and not one.
        """
        assert ErrorCode.IMAGE_PROVIDER_FAILED is not ErrorCode.PROVIDER_FAILED
        assert STATUS_BY_ERROR_CODE[ErrorCode.IMAGE_PROVIDER_FAILED] == 502
        assert STATUS_BY_ERROR_CODE[ErrorCode.PROVIDER_FAILED] == 502

    def test_an_unknown_code_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ProductContentError(code="disk_full", message="Sem espaço.")  # type: ignore[arg-type]


class TestFitTitle:
    """FR-010, FR-011: a title that overshoots is cut at the last whole word that fits.

    The rule exists because `Titles` refuses an over-long title outright. A model that writes
    63 characters has not failed -- it has written three characters too many -- so the service
    cuts it rather than turning the run into an error the seller cannot act on.
    """

    def test_a_title_inside_its_limit_is_returned_unchanged(self) -> None:
        title = "Suporte de Headset Preto Fosco Impresso em 3D"

        assert fit_title(title, SHORT_TITLE_LIMIT) == title

    def test_a_title_exactly_at_its_limit_is_returned_unchanged(self) -> None:
        title = "a" * SHORT_TITLE_LIMIT

        assert fit_title(title, SHORT_TITLE_LIMIT) == title

    def test_an_over_long_title_is_cut_at_the_last_whole_word(self) -> None:
        assert fit_title("abcde fghij klmno", 12) == "abcde fghij"

    def test_the_cut_never_lands_mid_word(self) -> None:
        """The word "fghijklmno" does not fit, so it goes entirely rather than partly."""
        assert fit_title("abcde fghijklmno", 10) == "abcde"

    def test_a_word_ending_exactly_on_the_limit_survives_whole(self) -> None:
        assert fit_title("abcdefghij klmno", 10) == "abcdefghij"

    def test_a_single_word_longer_than_the_limit_is_cut_hard(self) -> None:
        """A hard cut is wrong-looking, but an empty title breaks the contract outright."""
        assert fit_title("abcdefghijklmno", 10) == "abcdefghij"

    def test_surrounding_whitespace_is_stripped(self) -> None:
        assert fit_title("   Suporte de Headset   ", SHORT_TITLE_LIMIT) == "Suporte de Headset"

    def test_whitespace_left_by_the_cut_is_stripped(self) -> None:
        assert fit_title("abcde   fghij", 8) == "abcde"

    def test_a_dangling_comma_left_by_the_cut_is_stripped(self) -> None:
        """Cutting after "preto," would publish a title that ends on a comma."""
        assert fit_title("Suporte preto, com base larga", 14) == "Suporte preto"

    def test_a_dangling_dash_left_by_the_cut_is_stripped(self) -> None:
        assert fit_title("Suporte de Headset — Base Larga", 21) == "Suporte de Headset"

    def test_accented_portuguese_counts_characters_not_bytes(self) -> None:
        """60 accented characters are 120 bytes in UTF-8. Counting bytes would halve the title."""
        accented = "ç" * SHORT_TITLE_LIMIT

        assert fit_title(accented, SHORT_TITLE_LIMIT) == accented
        assert len(accented.encode("utf-8")) == 2 * SHORT_TITLE_LIMIT

    def test_an_accented_title_over_the_limit_is_cut_by_characters(self) -> None:
        over = "ção " * 20  # 80 characters, 100 bytes

        fitted = fit_title(over, 10)

        assert fitted == "ção ção"
        assert len(fitted) <= 10


class TestFitTitles:
    """`fit_titles` is the only way this feature builds a `Titles`."""

    def test_each_title_gets_its_own_marketplace_limit(self) -> None:
        draft = DraftTitles(short="palavra " * 20, long="palavra " * 40)

        titles = fit_titles(draft)

        assert isinstance(titles, Titles)
        assert len(titles.short) <= SHORT_TITLE_LIMIT
        assert len(titles.long) <= LONG_TITLE_LIMIT
        assert titles.short.endswith("palavra")
        assert titles.long.endswith("palavra")

    def test_titles_already_inside_their_limits_pass_through(self) -> None:
        draft = DraftTitles(short="Suporte de Headset", long="Suporte de Headset em 3D")

        titles = fit_titles(draft)

        assert titles.short == "Suporte de Headset"
        assert titles.long == "Suporte de Headset em 3D"

    def test_a_draft_accepts_a_title_over_the_limit(self) -> None:
        """`DraftTitles` is the "before": overshooting is the model's normal behaviour."""
        draft = DraftTitles(short="a" * 95, long="b" * 200)

        assert len(draft.short) == 95
        assert len(fit_titles(draft).short) == SHORT_TITLE_LIMIT

    def test_an_empty_draft_title_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            DraftTitles(short="", long="ok")


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 "


class TestSniffMediaType:
    """FR-018: the bytes decide what a photo is, never the label the caller put on it."""

    @pytest.mark.parametrize(
        ("data", "expected"),
        [
            (JPEG, "image/jpeg"),
            (PNG, "image/png"),
            (WEBP, "image/webp"),
        ],
    )
    def test_magic_bytes_identify_each_accepted_format(self, data: bytes, expected: str) -> None:
        assert sniff_media_type(data) == expected
        assert expected in ACCEPTED_PHOTO_MEDIA_TYPES

    def test_an_empty_body_is_not_an_image(self) -> None:
        assert sniff_media_type(b"") is None

    def test_a_pdf_is_not_an_image(self) -> None:
        assert sniff_media_type(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3") is None

    def test_a_truncated_riff_header_is_not_a_webp(self) -> None:
        """RIFF alone is any number of formats; only RIFF....WEBP is one of ours."""
        assert sniff_media_type(b"RIFF\x24\x00\x00\x00WEB") is None

    def test_a_riff_container_that_is_not_webp_is_refused(self) -> None:
        assert sniff_media_type(b"RIFF\x24\x00\x00\x00WAVEfmt ") is None

    def test_a_truncated_jpeg_marker_is_refused(self) -> None:
        assert sniff_media_type(b"\xff\xd8") is None


def _part(data: bytes, declared: str = "") -> tuple[str, bytes]:
    """One received multipart part: what it claimed to be, and what it actually is."""
    return (declared, data)


class TestValidatePhotos:
    """FR-001, FR-018, FR-019: what the service refuses before it spends a cent."""

    def test_one_photo_becomes_one_validated_photo(self) -> None:
        photos = validate_photos([_part(JPEG, "image/jpeg")])

        assert len(photos) == 1
        assert photos[0].index == 0
        assert photos[0].media_type == "image/jpeg"
        assert photos[0].data == JPEG

    def test_photos_keep_the_order_they_arrived_in(self) -> None:
        """The note may say "a segunda foto", so position is part of the meaning."""
        photos = validate_photos([_part(JPEG), _part(PNG), _part(WEBP)])

        assert [photo.index for photo in photos] == [0, 1, 2]
        assert [photo.media_type for photo in photos] == ["image/jpeg", "image/png", "image/webp"]

    def test_no_parts_at_all_is_refused_without_naming_a_photo(self) -> None:
        with pytest.raises(RequestRejected) as raised:
            validate_photos([])

        assert raised.value.error.code is ErrorCode.NO_PHOTO
        assert raised.value.error.photo_index is None
        assert STATUS_BY_ERROR_CODE[raised.value.error.code] == 400

    def test_more_than_five_parts_is_refused_without_naming_a_photo(self) -> None:
        with pytest.raises(RequestRejected) as raised:
            validate_photos([_part(JPEG)] * (MAX_PHOTOS + 1))

        assert raised.value.error.code is ErrorCode.TOO_MANY_PHOTOS
        assert raised.value.error.photo_index is None

    def test_exactly_five_photos_at_the_size_limit_are_accepted(self) -> None:
        """The boundary is inside the agreement, not outside it."""
        at_limit = JPEG + b"\x00" * (MAX_PHOTO_BYTES - len(JPEG))
        assert len(at_limit) == MAX_PHOTO_BYTES

        photos = validate_photos([_part(at_limit, "image/jpeg")] * MAX_PHOTOS)

        assert len(photos) == MAX_PHOTOS

    def test_a_part_that_is_not_an_image_names_its_index(self) -> None:
        with pytest.raises(RequestRejected) as raised:
            validate_photos([_part(JPEG), _part(b"%PDF-1.7", "application/pdf")])

        assert raised.value.error.code is ErrorCode.UNSUPPORTED_FORMAT
        assert raised.value.error.photo_index == 1

    def test_a_part_over_the_size_limit_names_its_index(self) -> None:
        too_big = PNG + b"\x00" * (MAX_PHOTO_BYTES + 1 - len(PNG))

        with pytest.raises(RequestRejected) as raised:
            validate_photos([_part(JPEG), _part(JPEG), _part(too_big, "image/png")])

        assert raised.value.error.code is ErrorCode.PHOTO_TOO_LARGE
        assert raised.value.error.photo_index == 2
        assert STATUS_BY_ERROR_CODE[raised.value.error.code] == 413

    def test_a_photo_whose_label_lies_is_refused(self) -> None:
        """Quickstart step 8: a PNG renamed to .jpg and sent as image/jpeg.

        The bytes are an accepted format, so sniffing alone would wave it through. A caller
        that contradicts itself is refused, because the service cannot tell which half to
        believe -- and the provider is told the type the service verified, never the claim.
        """
        with pytest.raises(RequestRejected) as raised:
            validate_photos([_part(PNG, "image/jpeg")])

        assert raised.value.error.code is ErrorCode.UNSUPPORTED_FORMAT
        assert raised.value.error.photo_index == 0

    def test_an_undeclared_part_is_judged_by_its_bytes_alone(self) -> None:
        photos = validate_photos([_part(WEBP)])

        assert photos[0].media_type == "image/webp"

    def test_the_common_image_jpg_spelling_is_not_treated_as_a_contradiction(self) -> None:
        """ "image/jpg" is not a media type, but it is what many clients send for a JPEG."""
        photos = validate_photos([_part(JPEG, "image/jpg")])

        assert photos[0].media_type == "image/jpeg"

    def test_the_first_offending_photo_in_received_order_is_the_one_reported(self) -> None:
        too_big = JPEG + b"\x00" * (MAX_PHOTO_BYTES + 1 - len(JPEG))

        with pytest.raises(RequestRejected) as raised:
            validate_photos([_part(too_big, "image/jpeg"), _part(b"%PDF-1.7")])

        assert raised.value.error.code is ErrorCode.PHOTO_TOO_LARGE
        assert raised.value.error.photo_index == 0

    def test_every_refusal_carries_a_readable_portuguese_message(self) -> None:
        with pytest.raises(RequestRejected) as raised:
            validate_photos([])

        assert raised.value.error.message
        assert raised.value.error.message[0].isupper()


class TestEventOrderWithImages:
    """EDI-160: the images were added without disturbing the agreement already in place.

    The compatibility promise of contract 1.1 is that a receiver written against 1.0 keeps
    reading the same sequence. These tests are what makes that a fact rather than an intention.
    """

    def test_the_version_1_0_order_is_untouched(self) -> None:
        """If this ever changes, every storefront built against 1.0 breaks at once."""
        assert RESULT_EVENT_ORDER == (
            EventName.TITLES,
            EventName.DESCRIPTION,
            EventName.DIMENSIONS,
            EventName.OBJECTIONS,
            EventName.DONE,
        )

    def test_the_image_events_sit_between_objections_and_done(self) -> None:
        """Last but for `done`, so a receiver that ignores them sees exactly the 1.0 order."""
        assert FULL_RESULT_EVENT_ORDER.index(EventName.IMAGE) > FULL_RESULT_EVENT_ORDER.index(
            EventName.OBJECTIONS
        )
        assert FULL_RESULT_EVENT_ORDER.index(EventName.IMAGE_SUMMARY) == (
            FULL_RESULT_EVENT_ORDER.index(EventName.IMAGE) + 1
        )
        assert FULL_RESULT_EVENT_ORDER[-1] is EventName.DONE

    def test_dropping_the_image_events_gives_back_the_version_1_0_order(self) -> None:
        """The compatibility promise, stated as the identity it actually is."""
        without_images = tuple(
            name
            for name in FULL_RESULT_EVENT_ORDER
            if name not in {EventName.IMAGE, EventName.IMAGE_SUMMARY}
        )

        assert without_images == RESULT_EVENT_ORDER

    def test_every_event_has_a_payload_model(self) -> None:
        """Including the two new ones, so the contract-example test can validate them."""
        combined = {**PAYLOAD_BY_EVENT, **PAYLOAD_BY_EVENT_WITH_IMAGES}

        assert set(combined) == set(EventName)
