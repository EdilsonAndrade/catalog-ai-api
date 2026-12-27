"""The single composition point: where adapters are bound to ports.

Principle I requires wiring to happen in one place. No other module constructs an adapter,
which is what lets a test substitute a stand-in with one `dependency_overrides` entry.
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from catalog_ai.application.ports import LlmPort
from catalog_ai.infrastructure.anthropic_llm import AnthropicLlm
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


SettingsDep = Annotated[Settings, Depends(get_settings)]
LlmDep = Annotated[LlmPort, Depends(get_llm)]
