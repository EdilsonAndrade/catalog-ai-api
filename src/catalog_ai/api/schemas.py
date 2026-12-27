"""Wire shapes for the HTTP interface."""

from typing import Literal

from pydantic import BaseModel, Field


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
