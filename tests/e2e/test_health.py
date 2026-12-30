"""End-to-end: the GET /health journey (User Story 1).

Driven through the real HTTP stack. Both clients are wired to `RaisingLlm` by default, so if
answering /health ever contacts the model provider, this test fails with a traceback pointing
at whatever made the call.
"""

from collections.abc import Callable
from importlib.metadata import version

from fastapi.testclient import TestClient

from catalog_ai.infrastructure.settings import Settings

HEALTH_FIELDS = {
    "status",
    "version",
    "anthropic_api_key_configured",
    # Added by EDI-160 so the panel can hide the image switch rather than offer a button
    # that can only fail. Additive: a consumer reading the first three is unaffected.
    "image_generation_available",
}


def test_health_reports_status_release_and_credential_presence(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    # --- With no credential configured ------------------------------------------------
    client = make_client(make_settings())
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()

    # Flat fields only: no nesting, no checks array, nothing extra. A consumer may rely on
    # these keys and on nothing else being present.
    assert set(body) == HEALTH_FIELDS
    assert body["status"] == "ok"
    assert body["anthropic_api_key_configured"] is False
    assert body["image_generation_available"] is False

    # The release comes from the installed distribution metadata, which uv generates from
    # pyproject.toml -- so pyproject.toml is the only place a human edits the version.
    assert body["version"] == version("catalog-ai")
    assert body["version"]

    # --- With a credential configured --------------------------------------------------
    configured = make_client(make_settings(anthropic_api_key="sk-ant-placeholder"))
    configured_response = configured.get("/health")

    assert configured_response.status_code == 200
    assert configured_response.json()["anthropic_api_key_configured"] is True

    # The flag says a credential exists; the credential itself never appears in the response.
    # This is what makes the endpoint safe to leave publicly reachable.
    assert "sk-ant-placeholder" not in configured_response.text

    # --- The endpoint is documented -----------------------------------------------------
    assert "/health" in client.get("/openapi.json").json()["paths"]


def test_health_reports_whether_image_generation_is_available(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    """T040, FR-033: the panel needs to know before it offers the switch.

    Reported from configuration alone. No image provider is contacted -- answering `/health`
    must never spend money, and this endpoint has no way to.
    """
    without = make_client(make_settings()).get("/health")
    assert without.json()["image_generation_available"] is False

    with_key = make_client(make_settings(gemini_api_key="gem-test-key")).get("/health")
    assert with_key.json()["image_generation_available"] is True

    # The two credentials are independent: text may be configured and images not.
    assert with_key.json()["anthropic_api_key_configured"] is False

    # And no key of either kind is echoed back.
    assert "gem-test-key" not in with_key.text
