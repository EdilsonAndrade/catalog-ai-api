"""Shapes and rules for the images `POST /v1/product-content` can produce, and their limits.

The written agreement is `contracts/product-content.md` version 1.1; these models are the
executable half of it, exactly as `product_content.py` is for version 1.0. Where the prose and
these shapes disagree, the prose wins and one of them is a bug.

Two rules from the specification are enforced *structurally* here rather than checked by a
caller, because both are promises the service must not be able to break by accident:

- **An oversized image cannot exist.** `GeneratedImage` refuses bytes over `MAX_IMAGE_BYTES`,
  so there is no code path that emits one (FR-016, SC-003 — a hard limit, not a target).
- **A measurement image without an established size cannot exist.** `overlay_for` is the only
  way to build a `MeasurementOverlay`, and it returns `None` for an unknown size, so the
  invented measurement FR-021 forbids is unrepresentable rather than merely unwritten.

Imports `product_content` in one direction only: this module needs its error codes, its
`Dimensions` and its `RequestRejected`, and nothing there imports back. That is also why the
event-payload map that includes images lives here (`PAYLOAD_BY_EVENT_WITH_IMAGES`) rather than
being mutated into `product_content.PAYLOAD_BY_EVENT`, which would need a cycle to populate.

No I/O, no FastAPI, no provider SDK: the guard in tests/unit/test_architecture.py keeps it so.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from catalog_ai.domain.product_content import (
    Dimensions,
    ErrorCode,
    EventName,
    ProductContentError,
    RequestRejected,
)

# --------------------------------------------------------------------------------------
# Constants. Product decisions, so they live in `domain` beside the title limits and the
# run timeouts -- not in settings, which is for what differs per environment (FR-039).
# --------------------------------------------------------------------------------------

MIN_SCENE_IMAGES = 3
"""The fewest a run may be asked for. Three is what a listing needs (FR-017)."""

MAX_SCENE_IMAGES = 9
"""The most a run may be asked for. Also the cost guard: nine images is about 35 cents."""

DEFAULT_SCENE_IMAGES = 3
"""What a seller who asks for no particular number gets."""

MARKETPLACE_PHOTO_WARNING_THRESHOLD = 6
"""Mercado Livre carries six photographs per listing.

Above this the panel warns that the extra images will reach the site but not that marketplace
(FR-032). It warns; it never blocks -- the site gallery takes them all.
"""

OUTPUT_EDGE_PX = 1200
"""Square 1200x1200, which is exactly the resolution the storefront's upload path recommends."""

MAX_IMAGE_BYTES = 1 * 1024 * 1024
"""1 MB. Deliberately tighter than the 5 MB allowed for photos coming *in*."""

OUTPUT_MEDIA_TYPE: Literal["image/jpeg"] = "image/jpeg"
"""JPEG, because some marketplace uploads still refuse WebP.

Typed as the literal rather than as `str` so the wire model's own `Literal` field can be built
from it without a cast: one constant, one spelling, checked by the type system.
"""

JPEG_QUALITY_LADDER: tuple[int, ...] = (90, 85, 80, 75)
"""Quality steps tried in order until the encoded bytes fit `MAX_IMAGE_BYTES`.

A ladder rather than one fixed quality because the ceiling has to be *measured* after encoding:
a busy generated scene at quality 90 can exceed 1 MB where a plain one does not. Below 75 the
image is not delivered at all, rather than shipped visibly degraded.
"""

PER_IMAGE_TIMEOUT_SECONDS = 60
"""No single image may take longer than this (FR-023)."""

IMAGE_RUN_BASE_SECONDS = 45
IMAGE_RUN_SECONDS_PER_IMAGE = 40
"""The image part's whole budget is `base + per_image x count` (FR-023).

It scales with the count because a nine-image run legitimately takes three times as long as a
three-image one, and a flat limit would either strangle the large request or let a hung small one
run on. Tests patch these to keep the suite fast.
"""

IMAGE_RETRIES = 1
"""One more attempt per failed image, then give up on that image alone (FR-025).

The constitution's third principle in its narrowest form: retry once, then a clear report. The
retry is per *image*, so one bad image costs one extra attempt rather than restarting the run.
"""


class ImageKind(StrEnum):
    """What a generated picture is for."""

    SCENE = "scene"
    """The real product in a generated environment."""

    MEASUREMENT = "measurement"
    """The real product with its dimension lines and figures drawn over it."""


class _Strict(BaseModel):
    """Rejects unknown fields, so a contract example with a stray key fails the test."""

    model_config = ConfigDict(extra="forbid")


class GeneratedImage(_Strict):
    """One produced picture, after normalisation. What the use case yields.

    Holds raw bytes rather than base64: base64 is transport, and the API layer adds it on the
    way out, exactly as `Photo` holds raw bytes on the way in.

    Constructing one **is** the assertion that the contract's promises hold -- square, JPEG and
    within the byte ceiling. Code that wants to emit an image it has not normalised cannot build
    this object, which is the point.
    """

    kind: ImageKind
    position: Annotated[int, Field(ge=0)]
    media_type: str
    data: bytes

    @field_validator("media_type")
    @classmethod
    def _media_type_is_the_agreed_one(cls, value: str) -> str:
        if value != OUTPUT_MEDIA_TYPE:
            raise ValueError(f"media_type must be {OUTPUT_MEDIA_TYPE}")
        return value

    @model_validator(mode="after")
    def _within_the_byte_ceiling(self) -> "GeneratedImage":
        if not self.data:
            raise ValueError("a generated image may not be empty")
        if len(self.data) > MAX_IMAGE_BYTES:
            raise ValueError(f"a generated image may not exceed {MAX_IMAGE_BYTES} bytes")
        return self


class GeneratedImageEvent(_Strict):
    """The `image` event: one picture on the wire, base64-encoded.

    A separate shape from `GeneratedImage` because the wire carries text and the domain carries
    bytes. The encoding itself happens in `api/schemas.py`; this only declares what the field is,
    so that `encode_event` can render it like every other result.
    """

    kind: Literal["scene", "measurement"]
    position: Annotated[int, Field(ge=0)]
    media_type: Literal["image/jpeg"]
    data_base64: Annotated[str, Field(min_length=1)]


class ImageSummary(_Strict):
    """The `image_summary` event: what was asked for against what arrived.

    Exists so that a short set is always *stated*. Without it, a run that produced five of nine
    images would look to the panel exactly like a run that was asked for five -- and the seller
    would never learn that four failed (FR-025a).
    """

    requested: Annotated[int, Field(ge=0)]
    delivered: Annotated[int, Field(ge=0)]
    measurement_included: bool

    @model_validator(mode="after")
    def _only_the_measurement_image_may_exceed_the_request(self) -> "ImageSummary":
        """`delivered` can beat `requested` by one, and only because of the measurement image.

        FR-020: the measurement image is produced *on top of* the requested number. Anything
        more than that is the service having produced images nobody asked for.
        """
        if self.delivered > self.requested + 1:
            raise ValueError(
                f"delivered ({self.delivered}) may exceed requested ({self.requested}) by at "
                "most one, and only for the measurement image"
            )
        return self


class MeasurementOverlay(_Strict):
    """The figures to draw on the measurement image, already formatted.

    Built only by `overlay_for`, never directly from a model's answer. That is what makes FR-041
    structural: the labels are derived from the same `Dimensions` the `dimensions` event carries,
    so the two cannot disagree, and no drawn number can be a model's hallucination.

    A label is `None` when that dimension was not established, and the drawing step leaves that
    line out altogether (FR-021, FR-041, amended 2026-12-29). `None` rather than `""` so a gap
    cannot be confused with an empty figure, and so that drawing an unestablished dimension is a
    type error rather than a blank line on a published photograph.
    """

    width_label: Annotated[str, Field(min_length=1)] | None = None
    height_label: Annotated[str, Field(min_length=1)] | None = None
    depth_label: Annotated[str, Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def _at_least_one_figure_is_drawn(self) -> "MeasurementOverlay":
        """An overlay with nothing to draw must not exist: `overlay_for` returns `None` instead.

        Without this the measurement image could be produced as a plain photograph carrying no
        figures at all, which is a wasted image and a silent failure of the thing it is for.
        """
        if not (self.width_label or self.height_label or self.depth_label):
            raise ValueError("a measurement overlay must carry at least one figure")
        return self


class ImageRequest(_Strict):
    """What the seller asked of the image part of a run.

    `scene_instruction` is the note as the generation sees it. The note is *not* split here into
    "the part about the scene" and "the part about the product": that judgement belongs to the
    model, and the prompt file tells it to ignore any instruction to alter the product (FR-014).
    Splitting free text with code would be a worse version of the same judgement.
    """

    scene_count: Annotated[int, Field(ge=MIN_SCENE_IMAGES, le=MAX_SCENE_IMAGES)] = (
        DEFAULT_SCENE_IMAGES
    )
    scene_instruction: str = ""

    overlay: MeasurementOverlay | None = None
    """The measurement image's figures, or `None` for no measurement image.

    Already resolved by `overlay_for` rather than carried as raw `Dimensions`, so by the time a
    request exists the question "is there a measurement image?" has one answer and the figures
    are settled. FR-020: it is produced on top of `scene_count`, never counted against it.

    This is why `MeasurementOverlay` is defined above `ImageRequest` rather than beside the rule
    that builds it -- Pydantic evaluates the annotation when the class is created.
    """


class GenerationParts(_Strict):
    """Which parts of a run to produce -- the panel's switches, as the service sees them.

    Every field defaults to `True`, which is what makes a request that sends no switches behave
    exactly as it did before this feature existed. The storefront's current call keeps working
    unchanged, and so does anything else written against contract 1.0.
    """

    images: bool = True
    text: bool = True
    """The titles and the description together: the seller writes copy, not fields."""

    objections: bool = True

    @model_validator(mode="after")
    def _at_least_one_part_is_wanted(self) -> "GenerationParts":
        if not (self.images or self.text or self.objections):
            raise ValueError("at least one part of the run must be requested")
        return self

    @property
    def needs_facts(self) -> bool:
        """Whether the text provider has to be called at all.

        The facts call returns the titles, the dimensions and the objections together, so it is
        needed by either the text or the objections. With both switched off it is skipped
        entirely and the run costs nothing from that provider.
        """
        return self.text or self.objections


PAYLOAD_BY_EVENT_WITH_IMAGES: dict[EventName, type[BaseModel]] = {
    EventName.IMAGE: GeneratedImageEvent,
    EventName.IMAGE_SUMMARY: ImageSummary,
}
"""Which model validates each image event's data. Used by the contract-example test.

Kept here rather than merged into `product_content.PAYLOAD_BY_EVENT` because populating that map
with these models would require `product_content` to import this module, and this module already
imports it. The test combines the two.
"""


# --------------------------------------------------------------------------------------
# Rules. Pure functions over data: no I/O, no clock, no provider -- so each one is a unit
# test with its boundary cases and nothing else.
# --------------------------------------------------------------------------------------


def resolve_scene_count(asked: int | None) -> int:
    """How many scene images to produce, or refuse the request.

    FR-017 and FR-018. `None` means the seller asked for no particular number and gets the
    default; anything outside the agreed range is refused *before* a provider is called, so a
    mistyped number costs nothing.

    Raises:
        RequestRejected: with `invalid_image_count` and the allowed range in the message.
    """
    if asked is None:
        return DEFAULT_SCENE_IMAGES
    if not MIN_SCENE_IMAGES <= asked <= MAX_SCENE_IMAGES:
        raise RequestRejected(
            ProductContentError(
                code=ErrorCode.INVALID_IMAGE_COUNT,
                message=(f"Peça de {MIN_SCENE_IMAGES} a {MAX_SCENE_IMAGES} imagens."),
            )
        )
    return asked


def resolve_parts(
    images: bool | None = None,
    text: bool | None = None,
    objections: bool | None = None,
) -> GenerationParts:
    """Which parts to produce, with absent meaning "yes", or refuse the request.

    FR-001 and FR-002. Absent is `True` for every part, so omitting the switches asks for
    everything -- the behaviour of contract 1.0.

    Raises:
        RequestRejected: with `nothing_requested` when every part is switched off. A run that
            can produce nothing is refused rather than answered with an empty stream, which the
            panel would have to interpret as a failure anyway.
    """
    try:
        return GenerationParts(
            images=True if images is None else images,
            text=True if text is None else text,
            objections=True if objections is None else objections,
        )
    except ValueError as exc:
        raise RequestRejected(
            ProductContentError(
                code=ErrorCode.NOTHING_REQUESTED,
                message="Escolha ao menos uma coisa para gerar: imagens, texto ou objeções.",
            )
        ) from exc


def overlay_for(dimensions: Dimensions) -> MeasurementOverlay | None:
    """The figures for the measurement image, or `None` when there is no size to show.

    FR-019 and FR-021: a measurement image exists only when at least one dimension was
    genuinely established, and shows only the dimensions that were. `Dimensions` already
    guarantees that an unknown source carries three nulls and that any other source carries at
    least one measurement, so the shape has done the checking.

    Amended 2026-12-29: a size known only in part used to yield no overlay at all, because
    `Dimensions` could not express it. A note of "20cm de altura" now draws the height alone.

    Returning `None` rather than raising: no size is an ordinary, common outcome, not an error.
    """
    if not dimensions.established:
        return None

    return MeasurementOverlay(
        width_label=_label_or_none(dimensions.width_cm),
        height_label=_label_or_none(dimensions.height_cm),
        depth_label=_label_or_none(dimensions.length_cm),
    )


def _label_or_none(value: float | None) -> str | None:
    """A formatted figure, or nothing at all for a dimension that was never established."""
    return None if value is None else format_centimetres(value)


def format_centimetres(value: float) -> str:
    """Format one measurement for drawing: `20 cm`, `20,5 cm`.

    A whole number loses its decimal point, because "20,0 cm" reads like a precision the tape
    did not have. A fraction keeps one place and uses the comma Brazilian Portuguese writes it
    with -- this text is drawn on an image a Brazilian buyer reads, not parsed by anything.
    """
    rounded = round(value, 1)
    if rounded == int(rounded):
        return f"{int(rounded)} cm"
    return f"{rounded:.1f} cm".replace(".", ",")


def fits_byte_ceiling(data: bytes) -> bool:
    """Whether `data` is a non-empty image within the agreed ceiling (FR-016)."""
    return 0 < len(data) <= MAX_IMAGE_BYTES


def image_budget_seconds(count: int) -> int:
    """The whole image part's budget for `count` scene images (FR-023).

    Scales with the count: about 2 min 45 s for three, 6 min 45 s for nine. The measurement
    image rides inside the same budget rather than extending it -- it is one more image, and the
    base term covers it.
    """
    return IMAGE_RUN_BASE_SECONDS + IMAGE_RUN_SECONDS_PER_IMAGE * count


def warns_about_marketplace_limit(count: int) -> bool:
    """Whether to warn that Mercado Livre carries fewer photographs than this (FR-032)."""
    return count > MARKETPLACE_PHOTO_WARNING_THRESHOLD


ImageEventPayload = GeneratedImage | ImageSummary
"""What an image result carries before the API layer renders it.

`GeneratedImage` rather than `GeneratedImageEvent`: the use case yields the domain object, with
raw bytes, and the API layer base64-encodes it on the way out. Kept as its own union rather than
folded into `product_content.EventPayload` because that would need `product_content` to import
this module, which already imports it.
"""
