"""Wire shapes for the HTTP interface."""

import base64
from typing import Literal

from pydantic import BaseModel, Field

from catalog_ai.domain.product_image import (
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    GeneratedImageEvent,
)


class HealthResponse(BaseModel):
    """The `GET /health` body: three flat fields and nothing more.

    Kept separate from the `ServiceStatus` entity so the wire contract can change
    independently of the business-rule representation -- which is the point of keeping
    `domain` free of the API layer. Note the entity's `release` surfaces here as `version`,
    the external name consumers assert on.
    """

    status: Literal["ok"] = Field(description="Process liveness.")
    version: str = Field(description="The release answering this request.")
    anthropic_api_key_configured: bool = Field(
        description="Whether the provider credential is present in configuration."
    )
    image_generation_available: bool = Field(
        default=False,
        description=(
            "Whether an image provider credential is present, so the panel can hide the "
            "image switch instead of offering a button that can only fail."
        ),
    )


def image_event(image: GeneratedImage) -> GeneratedImageEvent:
    """Render one generated image for the wire.

    The single place base64 is applied. The domain holds raw bytes -- exactly as `Photo` does on
    the way in -- because base64 is a transport concern: it belongs to the fact that the result
    travels as JSON inside an SSE frame, not to what an image *is*.

    A 1 MB image becomes about 1.37 MB of text. Accepted deliberately in research.md §5: for at
    most ten images on an admin-only endpoint, the alternatives (a second endpoint with binary
    parts, or this service holding the files) cost far more complexity than the bytes are worth.
    """
    return GeneratedImageEvent(
        kind=image.kind.value,
        position=image.position,
        media_type=OUTPUT_MEDIA_TYPE,
        data_base64=base64.b64encode(image.data).decode("ascii"),
    )
