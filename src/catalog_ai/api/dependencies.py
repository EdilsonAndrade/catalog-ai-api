"""The single composition point: where adapters are bound to ports.

Principle I requires wiring to happen in one place. No other module constructs an adapter,
which is what lets a test substitute a stand-in with one `dependency_overrides` entry.
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from catalog_ai.application.ports import LlmPort, ProductContentLlmPort, ProductImageLlmPort
from catalog_ai.infrastructure.anthropic_llm import AnthropicLlm
from catalog_ai.infrastructure.gemini_images import GeminiImages
from catalog_ai.infrastructure.settings import Settings


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, read once.

    Cached because configuration does not change while the process runs. Tests clear the
    cache between cases (see tests/conftest.py).
    """
    return Settings()


def get_llm(settings: Annotated[Settings, Depends(get_settings)]) -> LlmPort:
    """Bind the Anthropic adapter to the LLM port."""
    return AnthropicLlm(settings)


def get_product_content_llm(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProductContentLlmPort:
    """Bind the same Anthropic adapter to the product-content port.

    The same class as `get_llm` returns, behind a second protocol: Principle III allows one
    adapter per provider, and this is the single place it is constructed for this feature. A
    test substitutes the whole provider with one `dependency_overrides` entry against this
    function -- which is also why the endpoint depends on the port and never on the adapter.
    """
    return AnthropicLlm(settings)


def get_product_image_llm(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProductImageLlmPort:
    """Bind the Gemini adapter to the image port.

    A *second provider*, not a second adapter for the first one: Claude produces no images. The
    adapter builds its SDK client lazily, so constructing this with no credential configured
    costs nothing and fails only if something actually asks for an image (FR-028).
    """
    return GeminiImages(settings)


SettingsDep = Annotated[Settings, Depends(get_settings)]
LlmDep = Annotated[LlmPort, Depends(get_llm)]
ProductContentLlmDep = Annotated[ProductContentLlmPort, Depends(get_product_content_llm)]
ProductImageLlmDep = Annotated[ProductImageLlmPort, Depends(get_product_image_llm)]
