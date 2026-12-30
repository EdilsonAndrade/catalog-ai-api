"""The business-rule view of what is true about this service right now."""

from typing import Literal

from pydantic import BaseModel, Field


class ServiceStatus(BaseModel):
    """Liveness, the answering release, and whether the provider credential is configured.

    `status` is constrained to a single value on purpose: if the process can build this
    object and answer, it is up. A free-form string would invite a "degraded" value that
    nothing in this feature is able to compute.

    Carries no secret and no provider-derived data. `provider_credential_configured` reports
    the presence of configuration only -- never the result of contacting a provider.
    """

    status: Literal["ok"] = "ok"
    release: str = Field(min_length=1, description="The release answering this request.")
    provider_credential_configured: bool

    image_provider_configured: bool = False
    """Whether an image provider credential is present (FR-033).

    Reported so the panel can hide the image switch rather than offer a button that can only
    fail. Like the field above it, this is the presence of configuration and never the result
    of contacting anyone -- answering `/health` must not spend money.

    Defaults to `False` so a deployment that never configured images reads as "no images",
    which is also the safe answer if this field is ever forgotten somewhere.
    """
