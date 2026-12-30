"""Use case: report what is true about this service right now."""

from catalog_ai.domain.service_status import ServiceStatus


def get_service_status(
    release: str,
    provider_credential_configured: bool,
    image_provider_configured: bool = False,
) -> ServiceStatus:
    """Build the service status from the release and whether the credential is configured.

    Both facts arrive as arguments rather than being looked up here. Resolving them means
    reading installed metadata and the environment, which is I/O and belongs in
    infrastructure. Keeping it out is what lets this run with no environment at all.
    """
    return ServiceStatus(
        status="ok",
        release=release,
        provider_credential_configured=provider_credential_configured,
        image_provider_configured=image_provider_configured,
    )
