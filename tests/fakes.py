"""Stand-ins for the model provider. No credential, no network, no cost.

Each satisfies its port structurally, without importing or inheriting from it. They live at
the test root rather than inside one level because all three levels may need them, and
duplicating a stand-in per level is exactly the drift this feature exists to prevent.

`RaisingLlm` and `StubLlm` stand in for `LlmPort`; `FakeProductContentLlm` stands in for
`ProductContentLlmPort`, which is a second protocol precisely so these first two keep working
with one method each.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence

from catalog_ai.application.errors import ProviderFailure
from catalog_ai.domain.product_content import (
    MIN_OBJECTIONS,
    Dimensions,
    DimensionSource,
    DraftTitles,
    Objection,
    Photo,
    ProductFacts,
    Titles,
)


class RaisingLlm:
    """Satisfies LlmPort, but fails loudly if anything actually calls it.

    For places where contacting the provider would itself be the bug -- `GET /health` above
    all. A stand-in that merely counts calls passes just as happily when the test forgets to
    assert on the count; this one turns an accidental provider call into a failure whose
    traceback points at the caller.
    """

    def generate_text(self, prompt: str) -> str:
        raise AssertionError(
            f"The model provider was contacted when it must not be. Prompt: {prompt!r}"
        )


class StubLlm:
    """Satisfies LlmPort by returning a canned response, recording what it was asked."""

    def __init__(self, response: str = "stub response") -> None:
        self.response = response
        self.prompts: list[str] = []

    def generate_text(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


class RaisingProductContentLlm:
    """Satisfies `ProductContentLlmPort`, but fails loudly if anything actually calls it.

    The product-content twin of `RaisingLlm`, and installed as the default stand-in by
    `make_client` for the same reason: a test that reaches the real provider should fail with a
    traceback pointing at whatever made the call, not pass because no key was configured.
    """

    async def draft_product_facts(self, photos: Sequence[Photo], note: str) -> ProductFacts:
        raise AssertionError(
            f"The model provider was contacted when it must not be: draft_product_facts with "
            f"{len(photos)} photo(s) and a {len(note)}-character note."
        )

    async def stream_description(
        self, photos: Sequence[Photo], note: str, titles: Titles
    ) -> AsyncIterator[str]:
        raise AssertionError(
            "The model provider was contacted when it must not be: stream_description."
        )
        yield ""  # unreachable; makes this an async generator, as the port requires


DEFAULT_SHORT_TITLE = "Suporte de Headset Preto Fosco Impresso em 3D"
DEFAULT_LONG_TITLE = (
    "Suporte de Headset em Impressão 3D Preto Fosco — Base Antiderrapante, "
    "Encaixe Universal para Fones Gamer e de Estúdio"
)
DEFAULT_CHUNKS = (
    "Suporte de headset impresso em 3D com acabamento preto fosco. ",
    "A base larga mantém o fone estável na mesa ",
    "e o encaixe aberto serve para modelos gamer e de estúdio.",
)
PROVIDER_ERROR_TEXT = (
    "anthropic.APIStatusError: 500 at https://api.anthropic.com/v1/messages "
    "(ANTHROPIC_API_KEY=sk-ant-not-a-real-key)"
)
"""A provider error string shaped like a real one, for the tests that prove it never leaks."""


class FakeProductContentLlm:
    """Satisfies `ProductContentLlmPort` with canned content and switchable failures.

    Every failure mode the contract has to cope with is a constructor switch, so a test says
    what should go wrong and asserts what the seller sees -- rather than patching the adapter,
    which would test the patch instead of the endpoint.

    Everything it was asked is recorded. `photo_batches` keeps the photos per call in the order
    they arrived, which is how the "a segunda foto" behaviour (FR-007) is checked without a
    live model.
    """

    def __init__(
        self,
        *,
        titles: tuple[str, str] = (DEFAULT_SHORT_TITLE, DEFAULT_LONG_TITLE),
        dimensions: Dimensions | None = None,
        objection_counts: Sequence[int] = (MIN_OBJECTIONS,),
        chunks: Sequence[str] = DEFAULT_CHUNKS,
        fail_before_facts: bool = False,
        fail_after_chunks: int | None = None,
        failure_reason: str = PROVIDER_ERROR_TEXT,
        stall_facts_seconds: float | None = None,
        stall_description_seconds: float | None = None,
    ) -> None:
        self.titles = titles
        self.dimensions = dimensions or Dimensions(source=DimensionSource.UNKNOWN)
        self.objection_counts = tuple(objection_counts)
        self.chunks = tuple(chunks)
        self.fail_before_facts = fail_before_facts
        self.fail_after_chunks = fail_after_chunks
        self.failure_reason = failure_reason
        self.stall_facts_seconds = stall_facts_seconds
        self.stall_description_seconds = stall_description_seconds

        self.calls: list[str] = []
        self.notes: list[str] = []
        self.photo_batches: list[tuple[Photo, ...]] = []
        self.titles_seen: list[Titles] = []

    @property
    def facts_calls(self) -> int:
        """How many times the facts call was made -- one more than one means a retry."""
        return self.calls.count("draft_product_facts")

    @property
    def description_calls(self) -> int:
        return self.calls.count("stream_description")

    async def draft_product_facts(self, photos: Sequence[Photo], note: str) -> ProductFacts:
        self.calls.append("draft_product_facts")
        self.photo_batches.append(tuple(photos))
        self.notes.append(note)

        if self.stall_facts_seconds is not None:
            await asyncio.sleep(self.stall_facts_seconds)
        if self.fail_before_facts:
            raise ProviderFailure(self.failure_reason)

        return ProductFacts(
            titles=DraftTitles(short=self.titles[0], long=self.titles[1]),
            dimensions=self.dimensions,
            objections=[
                Objection(objection=f"Dúvida {i + 1}?", answer=f"Resposta {i + 1}.")
                for i in range(self._objection_count())
            ],
        )

    async def stream_description(
        self, photos: Sequence[Photo], note: str, titles: Titles
    ) -> AsyncIterator[str]:
        self.calls.append("stream_description")
        self.photo_batches.append(tuple(photos))
        self.notes.append(note)
        self.titles_seen.append(titles)

        if self.stall_description_seconds is not None:
            await asyncio.sleep(self.stall_description_seconds)

        for sent, chunk in enumerate(self.chunks):
            if self.fail_after_chunks is not None and sent == self.fail_after_chunks:
                raise ProviderFailure(self.failure_reason)
            yield chunk

    def _objection_count(self) -> int:
        """The count for this call. The last entry repeats, so `(2,)` is wrong forever."""
        index = min(self.facts_calls - 1, len(self.objection_counts) - 1)
        return self.objection_counts[index]
