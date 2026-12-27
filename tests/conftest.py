"""Shared fixtures: configuration isolated from disk, and an HTTP client over the app."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from catalog_ai.api.app import create_app
from catalog_ai.api.dependencies import get_llm, get_settings
from catalog_ai.application.ports import LlmPort
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import RaisingLlm


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    """`get_settings` is cached for the life of the process; keep tests from leaking."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Build Settings from explicit values, ignoring any `.env` on disk.

    Without `_env_file=None`, a developer's own `.env` would change what the tests assert.
    """

    def _make(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)

    return _make


@pytest.fixture
def make_client() -> Iterator[Callable[..., TestClient]]:
    """Build an HTTP client over an app wired to the given settings and model stand-in.

    `settings` is passed to `create_app` *and* installed as a dependency override: the CORS
    middleware is configured when the app is built, so an override alone cannot reach it.

    The stand-in defaults to `RaisingLlm`, so any request that reaches the model provider
    fails the test instead of quietly succeeding.
    """
    created: list[TestClient] = []

    def _make(settings: Settings, llm: LlmPort | None = None) -> TestClient:
        app = create_app(settings=settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: llm if llm is not None else RaisingLlm()
        client = TestClient(app)
        created.append(client)
        return client

    yield _make
    for client in created:
        client.close()
