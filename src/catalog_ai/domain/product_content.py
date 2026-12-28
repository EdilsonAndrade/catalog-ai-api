"""Shapes exchanged by `POST /v1/product-content`, and the rules they must obey.

The written agreement is `contracts/product-content.md` at the repository root. These models are
the executable half of it: `tests/unit/test_contract_examples.py` parses that document's own
example streams and validates them against the models here, so the prose and the shapes cannot
drift apart silently.

The endpoint itself does not exist yet (EDI-158 writes the contract, not the endpoint). These
models carry no I/O, no FastAPI and no provider SDK, so they stay in `domain` (Principle I).

Field names are `snake_case`, matching the wire. The storefront mirrors them in
`lib/conteudoProduto/tipos.ts`.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class EventName(StrEnum):
    """The five result events, plus the error that can replace the tail of a run."""

    TITLES = "titles"
    DESCRIPTION = "description"
    DIMENSIONS = "dimensions"
    OBJECTIONS = "objections"
    DONE = "done"
    ERROR = "error"


RESULT_EVENT_ORDER: tuple[EventName, ...] = (
    EventName.TITLES,
    EventName.DESCRIPTION,
    EventName.DIMENSIONS,
    EventName.OBJECTIONS,
    EventName.DONE,
)
"""The fixed order of a successful run. `description` may repeat; the others arrive once."""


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
        """Dimensions are never invented, and never partly invented to fill the shape.

        `unknown` means all three are absent; any other source means all three are present.
        A run that knows only the height reports `unknown`, not a height with two guesses.
        """
        measurements = (self.length_cm, self.width_cm, self.height_cm)
        if self.source is DimensionSource.UNKNOWN:
            if any(value is not None for value in measurements):
                raise ValueError(
                    "source 'unknown' requires length_cm, width_cm and height_cm to be null"
                )
        elif any(value is None for value in measurements):
            raise ValueError(
                f"source '{self.source.value}' requires length_cm, width_cm and height_cm "
                "to all be present"
            )
        return self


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
}
"""The HTTP status each failure maps to, per the contract's table."""
