"""Ports: the provider-agnostic contracts the use cases depend on.

This module imports nothing but `typing`, and the import guard in
tests/unit/test_architecture.py keeps it that way.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class LlmPort(Protocol):
    """How the application reaches a language model.

    Structural, not nominal: the real adapter and the test stand-ins satisfy this without
    inheriting from it, so no test code has to import application internals to substitute for
    the provider.

    One operation by deliberate decision. Structured output, streaming and tool use each
    attach to the first feature that actually needs them, rather than being invented here.
    """

    def generate_text(self, prompt: str) -> str:
        """Send `prompt` to the model and return its text response."""
        ...
