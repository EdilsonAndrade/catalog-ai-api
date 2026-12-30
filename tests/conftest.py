"""Shared fixtures: configuration isolated from disk, and an HTTP client over the app."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from catalog_ai.api.app import create_app
from catalog_ai.api.dependencies import (
    get_llm,
    get_product_content_llm,
    get_product_image_llm,
    get_settings,
)
from catalog_ai.application.ports import LlmPort, ProductContentLlmPort, ProductImageLlmPort
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import RaisingLlm, RaisingProductContentLlm, RaisingProductImageLlm


@pytest.fixture
def anyio_backend() -> str:
    """Run every `@pytest.mark.anyio` test on asyncio alone.

    anyio's plugin would otherwise offer trio as well, and trio is not a dependency of this
    project: the service runs on asyncio under uvicorn, so a second backend would test a
    runtime nothing deploys on.
    """
    return "asyncio"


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

    All three stand-ins default to the raising ones, so any request that reaches a model
    provider fails the test instead of quietly succeeding. That matters most for the image
    provider, which is billed per image: a test that accidentally reached it would otherwise
    pass and cost money.
    """
    created: list[TestClient] = []

    def _make(
        settings: Settings,
        llm: LlmPort | None = None,
        content_llm: ProductContentLlmPort | None = None,
        image_llm: ProductImageLlmPort | None = None,
    ) -> TestClient:
        app = create_app(settings=settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: llm if llm is not None else RaisingLlm()
        app.dependency_overrides[get_product_content_llm] = lambda: (
            content_llm if content_llm is not None else RaisingProductContentLlm()
        )
        app.dependency_overrides[get_product_image_llm] = lambda: (
            image_llm if image_llm is not None else RaisingProductImageLlm()
        )
        client = TestClient(app)
        created.append(client)
        return client

    yield _make
    for client in created:
        client.close()
