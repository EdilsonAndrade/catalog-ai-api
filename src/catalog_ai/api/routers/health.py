"""The service status endpoint."""

from fastapi import APIRouter

from catalog_ai.api.dependencies import SettingsDep
from catalog_ai.api.schemas import HealthResponse
from catalog_ai.application.use_cases.get_service_status import get_service_status
from catalog_ai.infrastructure.version import get_release

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service status")
def health(settings: SettingsDep) -> HealthResponse:
    """Report liveness, the answering release, and whether the provider credential is set.

    Deliberately does not depend on `LlmPort`. Answering this must never contact the model
    provider, and the surest way to guarantee that is to give the handler no way to do it.
    The credential is reported from configuration alone; no client is ever constructed.
    """
    status = get_service_status(
        release=get_release(),
        provider_credential_configured=settings.provider_credential_configured,
        image_provider_configured=settings.image_provider_configured,
    )
    return HealthResponse(
        status=status.status,
        version=status.release,
        anthropic_api_key_configured=status.provider_credential_configured,
        image_generation_available=status.image_provider_configured,
    )
