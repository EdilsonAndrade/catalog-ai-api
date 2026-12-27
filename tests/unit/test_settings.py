"""Unit test: how Settings resolves configuration from the environment.

The skeleton's only real business rule. Every Settings here is built with `_env_file=None`
so a developer's own `.env` on disk cannot change the outcome of a test run.
"""

import pytest

from catalog_ai.infrastructure.settings import DEFAULT_MODEL, Settings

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
