"""Shapes exchanged by `POST /v1/product-content`, and the rules they must obey.

The written agreement is `contracts/product-content.md` at the repository root. These models are
the executable half of it: `tests/unit/test_contract_examples.py` parses that document's own
example streams and validates them against the models here, so the prose and the shapes cannot
drift apart silently.

EDI-158 wrote the wire agreement; EDI-159 added the rules below it -- the title fit, the format
sniff and the request validation. Everything here carries no I/O, no FastAPI and no provider SDK,
so it stays in `domain` (Principle I).

Field names are `snake_case`, matching the wire. The storefront mirrors them in
`lib/conteudoProduto/tipos.ts`.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Marketplace title limits, counted in Unicode characters rather than bytes so accented
# Portuguese counts the way the seller sees it.
SHORT_TITLE_LIMIT = 60
"""Mercado Livre."""

LONG_TITLE_LIMIT = 120
"""Shopee."""

MIN_OBJECTIONS = 3
MAX_OBJECTIONS = 5

MIN_PHOTOS = 1
MAX_PHOTOS = 5

MAX_PHOTO_BYTES = 5 * 1024 * 1024
"""5 MB per photo."""

ACCEPTED_PHOTO_MEDIA_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
"""The storefront converts HEIC/HEIF before sending, so only these ever arrive."""

MAX_PHOTO_LONGEST_SIDE_PX = 1568
"""The storefront scales every photo down to this before sending."""


class DimensionSource(StrEnum):
    """Where a set of measurements came from. Never a guess dressed up as a measurement."""

    PROMPT = "prompt"
    """Stated in the seller's note."""

    PHOTO_ESTIMATE = "photo_estimate"
    """Estimated from a photo, for example a tape measure in shot."""

    UNKNOWN = "unknown"
    """No size could be established. All three measurements are then None."""


class ErrorCode(StrEnum):
    """Why a run failed. The same codes serve both delivery paths."""

    NO_PHOTO = "no_photo"
    TOO_MANY_PHOTOS = "too_many_photos"
    UNSUPPORTED_FORMAT = "unsupported_format"
    PHOTO_TOO_LARGE = "photo_too_large"
    PROVIDER_FAILED = "provider_failed"

    # EDI-160, contract version 1.1.
    INVALID_IMAGE_COUNT = "invalid_image_count"
    """Fewer than three or more than nine scene images were asked for."""

    NOTHING_REQUESTED = "nothing_requested"
    """Every part of the run was switched off, so there is nothing to produce."""

    IMAGE_PROVIDER_FAILED = "image_provider_failed"
    """The *images* failed while the text of the same run may be perfectly good.

    Deliberately distinct from `PROVIDER_FAILED`. The panel has to be able to tell the seller
    that the photographs failed and that the title and description they can see are still
    theirs to apply (FR-024, FR-026); one shared code could not say that.
    """


class EventName(StrEnum):
    """The five result events, plus the error that can replace the tail of a run."""

    TITLES = "titles"
    DESCRIPTION = "description"
    DIMENSIONS = "dimensions"
    OBJECTIONS = "objections"
    DONE = "done"
    ERROR = "error"

    # EDI-160, contract version 1.1.
    IMAGE = "image"
    """One generated image. Sent once per delivered image, as each one completes."""

    IMAGE_SUMMARY = "image_summary"
    """How many images were asked for and how many arrived. Sent once, after the last image."""


RESULT_EVENT_ORDER: tuple[EventName, ...] = (
    EventName.TITLES,
    EventName.DESCRIPTION,
    EventName.DIMENSIONS,
    EventName.OBJECTIONS,
    EventName.DONE,
)
"""The fixed order of a successful run. `description` may repeat; the others arrive once.

Unchanged by EDI-160, deliberately. This is the version 1.0 agreement, and a receiver written
against it must keep reading the same sequence -- which is exactly what the image events sitting
*after* `objections` preserves. See `FULL_RESULT_EVENT_ORDER` for a run that also has images.
"""

FULL_RESULT_EVENT_ORDER: tuple[EventName, ...] = (
    EventName.TITLES,
    EventName.DESCRIPTION,
    EventName.DIMENSIONS,
    EventName.OBJECTIONS,
    EventName.IMAGE,
    EventName.IMAGE_SUMMARY,
    EventName.DONE,
)
"""The order of a run that produces images too (contract 1.1 §2.1).

`image` may repeat, like `description`. Events for parts that were switched off are absent
rather than empty, so this is the order of what *does* arrive, not a checklist of what must.
"""


class _Strict(BaseModel):
    """Rejects unknown fields, so a contract example with a stray key fails the test."""

    model_config = ConfigDict(extra="forbid")


class Titles(_Strict):
    """The `titles` event: one title per marketplace, both always present."""

    short: Annotated[str, Field(min_length=1, max_length=SHORT_TITLE_LIMIT)]
    long: Annotated[str, Field(min_length=1, max_length=LONG_TITLE_LIMIT)]


class DescriptionChunk(_Strict):
    """One `description` event. The receiver joins the chunks in arrival order."""

    chunk: str


class Dimensions(_Strict):
    """The `dimensions` event: the product's size in centimetres, and where it came from."""

    length_cm: Annotated[float, Field(gt=0)] | None = None
    width_cm: Annotated[float, Field(gt=0)] | None = None
    height_cm: Annotated[float, Field(gt=0)] | None = None
    source: DimensionSource

    @model_validator(mode="after")
    def _measurements_match_source(self) -> "Dimensions":
        """Dimensions are never invented, and a gap is left as a gap.

        `unknown` means all three are absent; any other source means **at least one** is
        present. A run that establishes only the height reports that height with the other two
        null, which is the whole of what it knows and no more.

        Amended 2026-12-29 (EDI-160). It previously required all three for any source other
        than `unknown`, so a note reading "este produto tem 20cm de altura" was reported as no
        size at all -- while the description written in the same run used the 20 cm. The rule
        was meant to stop two measurements being invented to complete the set; it also threw
        away the one the seller had actually given. Discarding a known measurement is not the
        safe side of "never invent": the seller typed it, and the panel went on to tell them it
        could not be established.
        """
        measurements = (self.length_cm, self.width_cm, self.height_cm)
        if self.source is DimensionSource.UNKNOWN:
            if any(value is not None for value in measurements):
                raise ValueError(
                    "source 'unknown' requires length_cm, width_cm and height_cm to be null"
                )
        elif all(value is None for value in measurements):
            raise ValueError(
                f"source '{self.source.value}' requires at least one of length_cm, width_cm "
                "or height_cm to be present"
            )
        return self

    @property
    def established(self) -> bool:
        """Whether any measurement at all is known. The measurement image hangs on this."""
        return self.source is not DimensionSource.UNKNOWN


class Objection(_Strict):
    """A concern a buyer is likely to raise, paired with a short answer."""

    objection: Annotated[str, Field(min_length=1)]
    answer: Annotated[str, Field(min_length=1)]


class Objections(_Strict):
    """The `objections` event: three to five concerns, each answered."""

    items: Annotated[list[Objection], Field(min_length=MIN_OBJECTIONS, max_length=MAX_OBJECTIONS)]


class Done(_Strict):
    """The `done` event. Carries nothing; its arrival is the only signal that a run finished."""


class ProductContentError(_Strict):
    """A failure, on either delivery path.

    Before the stream opens it is the JSON body of a 400, 413 or 502 response and `status` is
    absent, because the status line carries it. Once the stream is open it is the data of an
    `error` event and `status` carries the equivalent code, so one receiver path handles both.
    """

    code: ErrorCode
    message: Annotated[str, Field(min_length=1)]
    status: int | None = None
    photo_index: Annotated[int, Field(ge=0)] | None = None


EventPayload = Titles | DescriptionChunk | Dimensions | Objections | Done | ProductContentError

PAYLOAD_BY_EVENT: dict[EventName, type[EventPayload]] = {
    EventName.TITLES: Titles,
    EventName.DESCRIPTION: DescriptionChunk,
    EventName.DIMENSIONS: Dimensions,
    EventName.OBJECTIONS: Objections,
    EventName.DONE: Done,
    EventName.ERROR: ProductContentError,
}
"""Which model validates which event's data. Used by the contract-example test."""


STATUS_BY_ERROR_CODE: dict[ErrorCode, Literal[400, 413, 502]] = {
    ErrorCode.NO_PHOTO: 400,
    ErrorCode.TOO_MANY_PHOTOS: 400,
    ErrorCode.UNSUPPORTED_FORMAT: 400,
    ErrorCode.PHOTO_TOO_LARGE: 413,
    ErrorCode.PROVIDER_FAILED: 502,
    # EDI-160, contract version 1.1. The two request-level codes are judged before any provider
    # call and so always travel as a status line; the image failure almost always travels as an
    # `error` event, because the image events come last and the stream is open by then.
    ErrorCode.INVALID_IMAGE_COUNT: 400,
    ErrorCode.NOTHING_REQUESTED: 400,
    ErrorCode.IMAGE_PROVIDER_FAILED: 502,
}
"""The HTTP status each failure maps to, per the contract's table."""


# --------------------------------------------------------------------------------------
# EDI-159: the shapes and rules the endpoint itself needs. Everything above is the wire
# agreement from EDI-158 and is unchanged.
# --------------------------------------------------------------------------------------

FIRST_RESULT_TIMEOUT_SECONDS = 30
"""The titles must be in hand within this, or the run is abandoned before the stream opens."""

TOTAL_RUN_TIMEOUT_SECONDS = 120
"""The whole run's ceiling.

Both limits are domain constants rather than settings because FR-017 is a product decision about
what a seller is willing to wait for, not something that differs per environment. Tests patch them
to keep the suite fast.
"""


class Photo(_Strict):
    """One validated photo, in the position it arrived in.

    A `Photo` only exists once it has passed `validate_photos`: constructing one is the
    assertion that the bytes really are an accepted image within the size limit. `media_type`
    is what the bytes turned out to be, never what the request claimed.

    The adapter base64-encodes `data` when it builds the provider request; the domain never
    does, because base64 is a transport concern.
    """

    index: Annotated[int, Field(ge=0)]
    media_type: str
    data: bytes

    @field_validator("media_type")
    @classmethod
    def _media_type_is_accepted(cls, value: str) -> str:
        if value not in ACCEPTED_PHOTO_MEDIA_TYPES:
            raise ValueError(f"media_type must be one of {sorted(ACCEPTED_PHOTO_MEDIA_TYPES)}")
        return value

    @model_validator(mode="after")
    def _within_the_size_limit(self) -> "Photo":
        if len(self.data) > MAX_PHOTO_BYTES:
            raise ValueError(f"a photo may not exceed {MAX_PHOTO_BYTES} bytes")
        return self


class DraftTitles(_Strict):
    """What the model returned, before the marketplace limits are applied.

    No maximum length, deliberately. `Titles` enforces 60 and 120, so validating the model's
    raw answer against it would turn "wrote a 63-character short title" into a failed run,
    when the agreed behaviour (FR-011) is to cut it at the last whole word. `DraftTitles` is
    the before, `Titles` is the after, and `fit_titles` is the rule between them.
    """

    short: Annotated[str, Field(min_length=1)]
    long: Annotated[str, Field(min_length=1)]


class ProductFacts(_Strict):
    """Everything the first model call returns: all of a run except the description.

    `objections` is a plain list rather than an `Objections`, because the 3--5 count is checked
    by the use case so that an out-of-range answer can be retried once (FR-016) instead of
    raising inside parsing, where a retry is no longer possible.
    """

    titles: DraftTitles
    dimensions: Dimensions
    objections: list[Objection]


class RequestRejected(Exception):
    """A request that breaks the agreement, carrying the response the contract specifies.

    An exception rather than a result-or-error return value, so the rules stay pure functions
    that a caller cannot forget to check. Caught in the API layer and turned into the JSON
    refusal; it never reaches the use case, and no provider call is made.
    """

    def __init__(self, error: ProductContentError) -> None:
        super().__init__(error.message)
        self.error = error


_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_RIFF_MAGIC = b"RIFF"
_WEBP_FORM = b"WEBP"
_WEBP_HEADER_BYTES = 12
"""RIFF, four bytes of length, then WEBP."""

_MEDIA_TYPE_ALIASES = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}
"""Spellings clients send that mean an accepted type.

Not a relaxation of FR-018: the bytes still decide what a photo *is*. These only stop a client's
sloppy label from being read as a contradiction of its own bytes.
"""

_DANGLING_TRAILERS = " \t\r\n,;:|/\\&-–—·("
"""Characters a title must not end on once it has been cut.

A full stop, a question mark and a closing bracket are deliberately absent: those end a phrase
legitimately, so stripping them would damage a title that was already fine.
"""


def fit_title(text: str, limit: int) -> str:
    """Cut `text` to at most `limit` characters, at the last whole word that fits.

    FR-011. Counted in Unicode characters, so accented Portuguese counts the way the seller
    sees it rather than the way UTF-8 stores it.

    A title with no space inside the limit -- one very long word -- is cut hard at the limit.
    That looks wrong, but an empty title would break the contract outright, and `Titles`
    refuses one.
    """
    stripped = text.strip()
    if len(stripped) <= limit:
        return stripped

    # The character at `limit` is included: a word that ends exactly on the limit fits whole.
    cut_at = next(
        (index for index in range(limit, -1, -1) if stripped[index].isspace()),
        -1,
    )
    candidate = stripped[:cut_at].rstrip(_DANGLING_TRAILERS) if cut_at > 0 else ""
    return candidate if candidate else stripped[:limit]


def fit_titles(draft: DraftTitles) -> "Titles":
    """Apply each marketplace's limit to the model's raw titles.

    The only place this feature builds a `Titles`, which is what makes an over-long title
    impossible to emit: the model's answer is a `DraftTitles` until this rule has run.
    """
    return Titles(
        short=fit_title(draft.short, SHORT_TITLE_LIMIT),
        long=fit_title(draft.long, LONG_TITLE_LIMIT),
    )


def sniff_media_type(data: bytes) -> str | None:
    """Return the media type `data` actually is, or None if it is none of the three.

    FR-018: the content decides, never the label the caller attached. Magic bytes only --
    `imghdr` was removed from the standard library in 3.13, and pulling in an image library to
    read eight bytes is a dependency Principle IV would not accept.
    """
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if (
        len(data) >= _WEBP_HEADER_BYTES
        and data.startswith(_RIFF_MAGIC)
        and data[8:_WEBP_HEADER_BYTES] == _WEBP_FORM
    ):
        return "image/webp"
    return None


def validate_photos(parts: Sequence[tuple[str, bytes]]) -> list["Photo"]:
    """Turn the received parts into `Photo`s, or refuse the request.

    Each part is `(declared_media_type, data)`, where the declared type is whatever the
    multipart part carried -- `""` when it carried none. Per-photo checks run in received
    order, so the index in a refusal is always the *first* offending photo.

    Raises:
        RequestRejected: with the contract's code and, where one photo is at fault, its
            zero-based index.
    """
    if len(parts) < MIN_PHOTOS:
        raise RequestRejected(
            ProductContentError(
                code=ErrorCode.NO_PHOTO,
                message=f"Envie pelo menos {MIN_PHOTOS} foto.",
            )
        )
    if len(parts) > MAX_PHOTOS:
        raise RequestRejected(
            ProductContentError(
                code=ErrorCode.TOO_MANY_PHOTOS,
                message=f"Envie no máximo {MAX_PHOTOS} fotos.",
            )
        )

    photos: list[Photo] = []
    for index, (declared, data) in enumerate(parts):
        media_type = sniff_media_type(data)
        if media_type is None or not _label_agrees(declared, media_type):
            raise RequestRejected(
                ProductContentError(
                    code=ErrorCode.UNSUPPORTED_FORMAT,
                    message=f"A foto {index + 1} não é JPEG, PNG ou WebP.",
                    photo_index=index,
                )
            )
        if len(data) > MAX_PHOTO_BYTES:
            raise RequestRejected(
                ProductContentError(
                    code=ErrorCode.PHOTO_TOO_LARGE,
                    message=f"A foto {index + 1} passa de {MAX_PHOTO_BYTES // (1024 * 1024)} MB.",
                    photo_index=index,
                )
            )
        photos.append(Photo(index=index, media_type=media_type, data=data))
    return photos


def _label_agrees(declared: str, sniffed: str) -> bool:
    """Whether a part's own label contradicts what its bytes turned out to be.

    An absent label agrees with anything: most callers send none, and the bytes are what the
    service trusts either way. A label that names a *different* accepted type is a caller
    contradicting itself, and the service cannot tell which half to believe.
    """
    label = declared.split(";", 1)[0].strip().lower()
    if not label:
        return True
    return _MEDIA_TYPE_ALIASES.get(label, label) == sniffed
