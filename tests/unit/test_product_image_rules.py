"""Unit tests: the image rules, which are the promises the feature cannot break by accident.

Two of these are structural rather than behavioural, and that is the point of testing them:

- an image over the byte ceiling cannot be *constructed*, so no code path can emit one;
- a measurement overlay cannot be built from an unknown size, so an invented measurement is
  unrepresentable rather than merely unwritten.

Everything here is a pure function or a model validator: no provider, no network, no clock.
"""

import pytest
from pydantic import ValidationError

from catalog_ai.application.errors import SAFE_IMAGE_FAILURE_MESSAGE
from catalog_ai.domain.product_content import (
    Dimensions,
    DimensionSource,
    ErrorCode,
    RequestRejected,
)
from catalog_ai.domain.product_image import (
    DEFAULT_SCENE_IMAGES,
    IMAGE_RUN_BASE_SECONDS,
    IMAGE_RUN_SECONDS_PER_IMAGE,
    MARKETPLACE_PHOTO_WARNING_THRESHOLD,
    MAX_IMAGE_BYTES,
    MAX_SCENE_IMAGES,
    MIN_SCENE_IMAGES,
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    ImageKind,
    ImageSummary,
    MeasurementOverlay,
    fits_byte_ceiling,
    format_centimetres,
    image_budget_seconds,
    overlay_for,
    resolve_parts,
    resolve_scene_count,
    warns_about_marketplace_limit,
)

JPEG = OUTPUT_MEDIA_TYPE


def _image(data: bytes, *, kind: ImageKind = ImageKind.SCENE, position: int = 0) -> GeneratedImage:
    return GeneratedImage(kind=kind, position=position, media_type=JPEG, data=data)


# --------------------------------------------------------------------------------------
# GeneratedImage: the byte ceiling and the format, enforced by construction (FR-016).
# --------------------------------------------------------------------------------------


def test_an_image_exactly_on_the_ceiling_is_allowed() -> None:
    """1 MB is the limit, inclusive. An off-by-one here would reject a legitimate image."""
    image = _image(b"x" * MAX_IMAGE_BYTES)

    assert len(image.data) == MAX_IMAGE_BYTES


def test_an_image_one_byte_over_the_ceiling_cannot_be_built() -> None:
    """SC-003 calls the ceiling a limit, not a target: a single breach is a defect.

    Refused at construction, so the guarantee does not depend on any caller remembering to
    check -- there is no code path that can emit an oversized image.
    """
    with pytest.raises(ValidationError, match=str(MAX_IMAGE_BYTES)):
        _image(b"x" * (MAX_IMAGE_BYTES + 1))


def test_an_empty_image_cannot_be_built() -> None:
    """Zero bytes is a provider that answered with nothing, not a picture."""
    with pytest.raises(ValidationError, match="may not be empty"):
        _image(b"")


def test_an_image_in_any_other_format_cannot_be_built() -> None:
    """The contract promises JPEG. A PNG that slipped past normalisation stops here."""
    with pytest.raises(ValidationError, match="image/jpeg"):
        GeneratedImage(kind=ImageKind.SCENE, position=0, media_type="image/png", data=b"x")


def test_an_image_position_is_never_negative() -> None:
    with pytest.raises(ValidationError):
        _image(b"x", position=-1)


# --------------------------------------------------------------------------------------
# ImageSummary: only the measurement image may exceed what was requested (FR-020).
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("requested", "delivered", "measurement"),
    [
        (3, 3, False),  # the ordinary full set
        (3, 4, True),  # the measurement image on top
        (3, 2, False),  # one failed after its retry, and that is stated
        (9, 0, False),  # everything failed; still reported rather than silently empty
    ],
)
def test_a_plausible_summary_is_accepted(requested: int, delivered: int, measurement: bool) -> None:
    summary = ImageSummary(
        requested=requested, delivered=delivered, measurement_included=measurement
    )

    assert summary.delivered == delivered


def test_a_summary_claiming_more_than_one_extra_image_is_refused() -> None:
    """Two more than requested means images nobody asked for, which is a bug not a bonus."""
    with pytest.raises(ValidationError, match="at most one"):
        ImageSummary(requested=3, delivered=5, measurement_included=True)


# --------------------------------------------------------------------------------------
# resolve_scene_count: FR-017 and FR-018.
# --------------------------------------------------------------------------------------


def test_asking_for_no_particular_number_gives_the_default() -> None:
    assert resolve_scene_count(None) == DEFAULT_SCENE_IMAGES == 3


@pytest.mark.parametrize("asked", [MIN_SCENE_IMAGES, 5, MAX_SCENE_IMAGES])
def test_a_count_inside_the_range_is_honoured(asked: int) -> None:
    assert resolve_scene_count(asked) == asked


@pytest.mark.parametrize("asked", [MIN_SCENE_IMAGES - 1, MAX_SCENE_IMAGES + 1, 0, -1, 100])
def test_a_count_outside_the_range_is_refused_with_the_range_named(asked: int) -> None:
    """Refused before any provider call, so a mistyped number costs nothing (FR-018).

    The message names the range, because "invalid image count" without it sends the seller
    guessing at what would have been acceptable.
    """
    with pytest.raises(RequestRejected) as caught:
        resolve_scene_count(asked)

    assert caught.value.error.code is ErrorCode.INVALID_IMAGE_COUNT
    assert "3" in caught.value.error.message
    assert "9" in caught.value.error.message


# --------------------------------------------------------------------------------------
# resolve_parts: FR-001 and FR-002.
# --------------------------------------------------------------------------------------


def test_sending_no_switches_asks_for_everything() -> None:
    """The compatibility promise: a contract 1.0 request still means "generate it all"."""
    parts = resolve_parts()

    assert (parts.images, parts.text, parts.objections) == (True, True, True)
    assert parts.needs_facts is True


@pytest.mark.parametrize(
    ("images", "text", "objections"),
    [
        (False, True, True),
        (True, False, True),
        (True, True, False),
        (True, False, False),
        (False, True, False),
        (False, False, True),
    ],
)
def test_any_combination_with_one_part_on_is_accepted(
    images: bool, text: bool, objections: bool
) -> None:
    parts = resolve_parts(images, text, objections)

    assert (parts.images, parts.text, parts.objections) == (images, text, objections)


def test_switching_everything_off_is_refused() -> None:
    """A run that can produce nothing is refused, not answered with an empty stream."""
    with pytest.raises(RequestRejected) as caught:
        resolve_parts(False, False, False)

    assert caught.value.error.code is ErrorCode.NOTHING_REQUESTED
    assert caught.value.error.message


@pytest.mark.parametrize(
    ("text", "objections", "expected"),
    [(True, True, True), (True, False, True), (False, True, True), (False, False, False)],
)
def test_the_facts_call_is_needed_only_for_text_or_objections(
    text: bool, objections: bool, expected: bool
) -> None:
    """With both switched off the text provider is not called at all, so the run costs nothing
    from it -- which is the whole reason a seller switches them off."""
    assert resolve_parts(True, text, objections).needs_facts is expected


# --------------------------------------------------------------------------------------
# overlay_for: FR-019, FR-021, FR-041. Nothing invented, ever.
# --------------------------------------------------------------------------------------


def test_an_unknown_size_yields_no_overlay() -> None:
    """The measurement image is unrepresentable without an established size.

    This is the rule that keeps a fabricated measurement off a listing: there is no overlay to
    draw, so there is nothing to draw it on.
    """
    assert overlay_for(Dimensions(source=DimensionSource.UNKNOWN)) is None


@pytest.mark.parametrize("source", [DimensionSource.PROMPT, DimensionSource.PHOTO_ESTIMATE])
def test_an_established_size_yields_the_figures_it_established(source: DimensionSource) -> None:
    """Both honest sources produce an overlay; only `unknown` does not."""
    overlay = overlay_for(
        Dimensions(length_cm=10, width_cm=15, height_cm=20, source=source),
    )

    assert overlay is not None
    # length is depth: the contract's `length_cm` is the front-to-back measurement.
    assert (overlay.width_label, overlay.height_label, overlay.depth_label) == (
        "15 cm",
        "20 cm",
        "10 cm",
    )


def test_a_height_alone_draws_the_height_alone() -> None:
    """Amended 2026-12-29, and the case that drove the whole change.

    A note reading "este produto tem 20cm de altura" now produces a measurement image showing
    that height, where before it produced none at all.
    """
    overlay = overlay_for(Dimensions(height_cm=20, source=DimensionSource.PROMPT))

    assert overlay is not None
    assert overlay.height_label == "20 cm"
    # No figure at all for what was never established -- not "0 cm", not an empty line.
    assert overlay.width_label is None
    assert overlay.depth_label is None


@pytest.mark.parametrize(
    ("known", "expected_label"),
    [("length_cm", "depth_label"), ("width_cm", "width_label"), ("height_cm", "height_label")],
)
def test_each_dimension_alone_labels_only_itself(known: str, expected_label: str) -> None:
    overlay = overlay_for(Dimensions(source=DimensionSource.PROMPT, **{known: 20}))

    assert overlay is not None
    labels = {"width_label", "height_label", "depth_label"}
    assert getattr(overlay, expected_label) == "20 cm"
    assert all(getattr(overlay, other) is None for other in labels - {expected_label})


def test_an_overlay_with_nothing_to_draw_cannot_be_built() -> None:
    """A measurement image carrying no figures is a wasted image and a silent failure.

    `overlay_for` returns `None` in that case; this makes the empty overlay unrepresentable, so
    no later change can start producing one by accident.
    """
    with pytest.raises(ValidationError):
        MeasurementOverlay()


def test_the_overlay_figures_come_from_the_dimensions_of_the_same_run() -> None:
    """FR-041: the drawn figures cannot disagree with the `dimensions` event.

    Structural rather than checked: both read the same object, so there is no second source of
    truth for a model to contradict.
    """
    dimensions = Dimensions(
        length_cm=7.5, width_cm=12.25, height_cm=30, source=DimensionSource.PROMPT
    )

    overlay = overlay_for(dimensions)

    assert overlay is not None
    assert overlay.depth_label == format_centimetres(dimensions.length_cm or 0)
    assert overlay.width_label == format_centimetres(dimensions.width_cm or 0)
    assert overlay.height_label == format_centimetres(dimensions.height_cm or 0)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (20, "20 cm"),
        (20.0, "20 cm"),
        (20.04, "20 cm"),  # rounds to a whole number, so it reads as one
        (20.5, "20,5 cm"),  # the comma a Brazilian buyer reads
        (12.25, "12,2 cm"),  # one decimal place; banker's rounding on the half
        (0.5, "0,5 cm"),
    ],
)
def test_a_measurement_is_written_the_way_a_buyer_reads_it(value: float, expected: str) -> None:
    """ "20,0 cm" would claim a precision the tape did not have, so a whole number loses the
    decimal entirely."""
    assert format_centimetres(value) == expected


# --------------------------------------------------------------------------------------
# The remaining small rules.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"", False),
        (b"x", True),
        (b"x" * MAX_IMAGE_BYTES, True),
        (b"x" * (MAX_IMAGE_BYTES + 1), False),
    ],
)
def test_the_byte_ceiling_check_is_inclusive(data: bytes, expected: bool) -> None:
    assert fits_byte_ceiling(data) is expected


@pytest.mark.parametrize(
    ("count", "expected"),
    [(3, 165), (5, 245), (9, 405)],
)
def test_the_image_budget_scales_with_the_number_requested(count: int, expected: int) -> None:
    """A flat limit would either strangle a nine-image run or let a hung three-image one run on."""
    assert image_budget_seconds(count) == expected
    assert expected == IMAGE_RUN_BASE_SECONDS + IMAGE_RUN_SECONDS_PER_IMAGE * count


@pytest.mark.parametrize(
    ("count", "expected"),
    [(3, False), (6, False), (7, True), (9, True)],
)
def test_the_marketplace_warning_starts_above_six(count: int, expected: bool) -> None:
    """Mercado Livre carries six per listing; at exactly six nothing is lost, so nothing warns."""
    assert warns_about_marketplace_limit(count) is expected
    assert MARKETPLACE_PHOTO_WARNING_THRESHOLD == 6


# --------------------------------------------------------------------------------------
# The seller-facing messages: T041. FR-024, FR-026.
# --------------------------------------------------------------------------------------


def _message_for(call: object) -> str:
    """The Portuguese the seller actually reads for a refusal."""
    with pytest.raises(RequestRejected) as raised:
        call()  # type: ignore[operator]
    return raised.value.error.message


class TestTheMessagesTheSellerReads:
    """Each names the part of the run it is about, in Portuguese, without jargon.

    Asserted as properties rather than as exact strings: pinning the wording would make every
    copy edit a failing test, while what actually matters is that the seller can tell *which*
    part went wrong and what to do about it.
    """

    @pytest.mark.parametrize(
        ("message", "must_mention"),
        [
            (_message_for(lambda: resolve_scene_count(12)), "imagens"),
            (_message_for(lambda: resolve_parts(False, False, False)), "gerar"),
            (SAFE_IMAGE_FAILURE_MESSAGE, "imagens"),
        ],
    )
    def test_each_message_names_what_it_is_about(self, message: str, must_mention: str) -> None:
        assert must_mention in message.lower()

    @pytest.mark.parametrize(
        "message",
        [
            _message_for(lambda: resolve_scene_count(2)),
            _message_for(lambda: resolve_parts(False, False, False)),
            SAFE_IMAGE_FAILURE_MESSAGE,
        ],
    )
    def test_each_message_is_a_readable_portuguese_sentence(self, message: str) -> None:
        assert message
        assert message[0].isupper(), "a message shown to a person starts as a sentence does"
        assert message.endswith((".", "!", "?"))
        # No identifier, no snake_case code, no English leaking through.
        assert "_" not in message
        assert not any(word in message.lower() for word in ("error", "failed", "none", "null"))

    def test_the_count_message_states_the_range_rather_than_only_refusing(self) -> None:
        """A refusal the seller cannot act on is a dead end."""
        message = _message_for(lambda: resolve_scene_count(99))

        assert str(MIN_SCENE_IMAGES) in message
        assert str(MAX_SCENE_IMAGES) in message

    def test_the_image_failure_message_says_the_text_survived(self) -> None:
        """FR-026: the seller must not think the whole run collapsed and start again."""
        assert "texto" in SAFE_IMAGE_FAILURE_MESSAGE.lower()
        assert "aplicad" in SAFE_IMAGE_FAILURE_MESSAGE.lower()

    def test_the_nothing_requested_message_lists_what_can_be_asked_for(self) -> None:
        message = _message_for(lambda: resolve_parts(False, False, False))

        for part in ("imagens", "texto", "objeç"):
            assert part in message.lower()
