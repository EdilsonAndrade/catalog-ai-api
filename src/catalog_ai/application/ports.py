"""Ports: the provider-agnostic contracts the use cases depend on.

This module imports the domain and `typing` and nothing else, so the shapes crossing a port are
the product's own rather than a provider's. The import guard in tests/unit/test_architecture.py
keeps it that way.
"""

from collections.abc import AsyncIterator, Sequence
from typing import Protocol, runtime_checkable

from catalog_ai.domain.product_content import Photo, ProductFacts, Titles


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


@runtime_checkable
class ProductContentLlmPort(Protocol):
    """How the application reaches a model that can see photos and write product content.

    A second protocol rather than two more methods on `LlmPort`, because `LlmPort`'s stand-ins
    implement `generate_text` alone and `GET /health` must keep using one of them. The same
    adapter satisfies both, so this adds a contract, not a second place that talks to a
    provider.

    Both operations are shaped in domain terms -- `Photo` in, `ProductFacts` out -- which is
    what lets the use case depend on this port and never on the provider's idea of tool use,
    streaming or structured output.
    """

    async def draft_product_facts(self, photos: Sequence[Photo], note: str) -> ProductFacts:
        """Everything but the description, from the photos and the seller's note.

        `note` is always a `str`; the API layer collapses absent and empty to `""` before the
        use case sees it, because the contract says the two are equivalent.

        Raises:
            ProviderFailure: the provider failed, or answered in a shape that cannot be read.
        """
        ...

    def stream_description(
        self, photos: Sequence[Photo], note: str, titles: Titles
    ) -> AsyncIterator[str]:
        """The description, in the pieces the provider produces it in.

        Takes the already-fitted titles as context, so the prose and the titles agree.

        Not `async def`: calling this returns the iterator, and awaiting happens per piece.

        Raises:
            ProviderFailure: the provider failed part-way through, or before the first piece.
        """
        ...
