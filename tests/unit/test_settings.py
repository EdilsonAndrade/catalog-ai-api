"""Unit test: how Settings resolves configuration from the environment.

The skeleton's only real business rule. Every Settings here is built with `_env_file=None`
so a developer's own `.env` on disk cannot change the outcome of a test run.
"""

import pytest
from pydantic import ValidationError

from catalog_ai.infrastructure.settings import (
    DEFAULT_IMAGE_CONCURRENCY,
    DEFAULT_IMAGE_MODEL,
    DEFAULT_MODEL,
    Settings,
)

CONFIG_VARS = ("ANTHROPIC_API_KEY", "CATALOG_AI_MODEL", "CATALOG_AI_CORS_ORIGINS")


def test_settings_resolve_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in CONFIG_VARS:
        monkeypatch.delenv(var, raising=False)

    # Nothing configured: the model falls back to the agreed default, no origin is permitted,
    # and the credential reads as absent. The service must be usable in exactly this state.
    bare = Settings(_env_file=None)
    assert bare.model == DEFAULT_MODEL == "claude-sonnet-5-6"
    assert bare.cors_origin_list == ()
    assert bare.provider_credential_configured is False

    # An empty key counts as absent: `ANTHROPIC_API_KEY=` in a .env must not report a
    # credential that cannot possibly work.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert Settings(_env_file=None).provider_credential_configured is False

    # Fully configured: every value comes from the environment, and the origin list is parsed
    # from the comma-separated form with whitespace stripped and empty entries discarded.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-placeholder")
    monkeypatch.setenv("CATALOG_AI_MODEL", "claude-opus-5-6")
    monkeypatch.setenv(
        "CATALOG_AI_CORS_ORIGINS", " http://localhost:3000 , ,http://localhost:3001,"
    )
    configured = Settings(_env_file=None)
    assert configured.model == "claude-opus-5-6"
    assert configured.cors_origin_list == ("http://localhost:3000", "http://localhost:3001")
    assert configured.provider_credential_configured is True

    # The secret never leaks through a repr, which is what `SecretStr` buys us.
    assert "sk-ant-placeholder" not in repr(configured)


IMAGE_CONFIG_VARS = (
    "GEMINI_API_KEY",
    "CATALOG_AI_IMAGE_MODEL",
    "CATALOG_AI_IMAGE_CONCURRENCY",
)


def test_image_provider_settings_resolve_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EDI-160: the image provider is configured separately and is optional.

    The service must start, answer /health and run its whole suite with no image credential at
    all -- image generation then reports itself unavailable (FR-028) rather than the process
    refusing to come up.
    """
    for var in IMAGE_CONFIG_VARS:
        monkeypatch.delenv(var, raising=False)

    bare = Settings(_env_file=None)
    assert bare.image_model == DEFAULT_IMAGE_MODEL == "gemini-2.5-flash-image"
    assert bare.image_concurrency == DEFAULT_IMAGE_CONCURRENCY == 3
    assert bare.image_provider_configured is False

    # An empty key counts as absent, exactly as it does for the text provider: `GEMINI_API_KEY=`
    # in a .env must not report a credential that cannot work.
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert Settings(_env_file=None).image_provider_configured is False

    monkeypatch.setenv("GEMINI_API_KEY", "AIza-placeholder")
    monkeypatch.setenv("CATALOG_AI_IMAGE_MODEL", "gemini-3-flash-image")
    monkeypatch.setenv("CATALOG_AI_IMAGE_CONCURRENCY", "5")
    configured = Settings(_env_file=None)
    assert configured.image_model == "gemini-3-flash-image"
    assert configured.image_concurrency == 5
    assert configured.image_provider_configured is True

    # The image credential must not leak through a repr either.
    assert "AIza-placeholder" not in repr(configured)


def test_the_two_providers_are_configured_independently(monkeypatch: pytest.MonkeyPatch) -> None:
    """One provider configured and the other not is a valid, supported state.

    This is the state a seller who only wants text generation runs in, and the state step 2 of
    the quickstart checks. Neither credential may be read from the other's variable.
    """
    for var in (*CONFIG_VARS, *IMAGE_CONFIG_VARS):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-placeholder")
    text_only = Settings(_env_file=None)
    assert text_only.provider_credential_configured is True
    assert text_only.image_provider_configured is False

    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-placeholder")
    images_only = Settings(_env_file=None)
    assert images_only.provider_credential_configured is False
    assert images_only.image_provider_configured is True


def test_image_concurrency_must_be_at_least_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero concurrency would be a service that accepts the request and generates nothing."""
    monkeypatch.setenv("CATALOG_AI_IMAGE_CONCURRENCY", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
