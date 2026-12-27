"""End-to-end: the GET /health journey (User Story 1).

Driven through the real HTTP stack. Both clients are wired to `RaisingLlm` by default, so if
answering /health ever contacts the model provider, this test fails with a traceback pointing
at whatever made the call.
"""

from collections.abc import Callable
from importlib.metadata import version

from fastapi.testclient import TestClient

from catalog_ai.infrastructure.settings import Settings

HEALTH_FIELDS = {"status", "version", "anthropic_api_key_configured"}


def test_health_reports_status_release_and_credential_presence(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    # --- With no credential configured ------------------------------------------------
    client = make_client(make_settings())
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()

    # Exactly three flat fields: no nesting, no checks array, nothing extra. A consumer may
    # rely on these three keys and on nothing else being present.
    assert set(body) == HEALTH_FIELDS
    assert body["status"] == "ok"
    assert body["anthropic_api_key_configured"] is False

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
