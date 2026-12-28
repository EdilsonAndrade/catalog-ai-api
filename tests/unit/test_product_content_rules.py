"""The rules the product content shapes enforce.

These are the business rules of the contract, so they get tests (Principle II). Plain field
declarations do not; what is tested here is the behaviour that can go wrong silently —
a title over a marketplace limit, an objection list outside its range, and above all a
dimension set that invents measurements it does not have.
"""

import pytest
from pydantic import ValidationError

from catalog_ai.domain.product_content import (
    LONG_TITLE_LIMIT,
    SHORT_TITLE_LIMIT,
    STATUS_BY_ERROR_CODE,
    Dimensions,
    DimensionSource,
    ErrorCode,
    Objection,
    Objections,
    ProductContentError,
    Titles,
)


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

    @pytest.mark.parametrize("missing", ["length_cm", "width_cm", "height_cm"])
    def test_a_known_source_missing_a_measurement_is_rejected(self, missing: str) -> None:
        """Partly known is reported as unknown, not as two measurements and a hole."""
        values: dict[str, float] = {"length_cm": 20, "width_cm": 15, "height_cm": 10}
        del values[missing]

        with pytest.raises(ValidationError, match="all be present"):
            Dimensions(source=DimensionSource.PROMPT, **values)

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
        }

    def test_an_unknown_code_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ProductContentError(code="disk_full", message="Sem espaço.")  # type: ignore[arg-type]
