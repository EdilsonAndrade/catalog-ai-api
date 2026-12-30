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
from catalog_ai.domain.product_image import ImageKind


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


def tiny_png(colour: tuple[int, int, int] = (200, 120, 40), size: int = 64) -> bytes:
    """A real, decodable PNG, built in-process.

    Deliberately a *real* image rather than `b"not-an-image"`: the normalisation pipeline and the
    measurement overlay then run for real against the fake provider, so the squaring, the resize,
    the JPEG encoding and the drawing are all exercised by the tests that use this stand-in.
    Mocking the pipeline instead would leave its promises -- square, JPEG, under 1 MB -- tested
    nowhere but in its own unit tests.

    Pillow is imported here rather than at module scope: `tests/fakes.py` is imported by the
    architecture guard's own test run, and keeping the import local makes it obvious that this
    is a test fixture's dependency and not the package's.
    """
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (size, size), colour).save(buffer, format="PNG")
    return buffer.getvalue()


class RaisingProductImageLlm:
    """Satisfies `ProductImageLlmPort`, but fails loudly if anything actually calls it.

    The image twin of `RaisingLlm` and `RaisingProductContentLlm`, and installed as the default
    stand-in for the same reason: a test that reaches a paid image provider should fail with a
    traceback pointing at whatever made the call, not pass quietly because no key was configured.
    """

    async def generate_image(
        self,
        photos: Sequence[Photo],
        instruction: str,
        kind: ImageKind,
        variation: int,
    ) -> bytes:
        raise AssertionError(
            "The image provider was contacted when it must not be: generate_image "
            f"({kind.value}, variation {variation}, {len(photos)} photo(s))."
        )


class FakeProductImageLlm:
    """Satisfies `ProductImageLlmPort` with a real tiny PNG and switchable failures.

    Every failure mode the feature has to cope with is a constructor switch, so a test says what
    should go wrong and asserts what the seller gets -- rather than patching the adapter, which
    would test the patch instead of the use case.

    `fail_variations` and `stall_variations` are keyed by the `variation` the port is called
    with, which is what lets a test make *one* image of a set fail and assert that the others
    still arrive (FR-025a). `attempts` records every call, so the retry rule (FR-025) is checked
    by counting rather than by trusting.
    """

    def __init__(
        self,
        *,
        image: bytes | None = None,
        fail_variations: Sequence[int] = (),
        fail_times: int | None = None,
        stall_variations: Sequence[int] = (),
        stall_seconds: float = 5.0,
        undecodable_variations: Sequence[int] = (),
        failure_reason: str = PROVIDER_ERROR_TEXT,
    ) -> None:
        self.image = image if image is not None else tiny_png()
        self.fail_variations = set(fail_variations)
        # None means "fail for ever"; a number means fail that many attempts and then succeed,
        # which is how "one retry rescued it" is told apart from "one retry was not enough".
        self.fail_times = fail_times
        self.stall_variations = set(stall_variations)
        self.stall_seconds = stall_seconds
        self.undecodable_variations = set(undecodable_variations)
        self.failure_reason = failure_reason

        self.attempts: list[tuple[ImageKind, int]] = []
        self.completed: list[tuple[ImageKind, int]] = []
        """Calls that ran all the way to an answer.

        Separate from `attempts`, which is recorded on the way in: the difference between
        the two is what a test needs to assert that an abandoned run really stopped work
        rather than merely stopped reading it.
        """

        self.instructions: list[str] = []
        self.photo_batches: list[tuple[Photo, ...]] = []

    def attempts_for(self, variation: int) -> int:
        """How many times one image was attempted. Two means it was retried exactly once."""
        return sum(1 for _, seen in self.attempts if seen == variation)

    @property
    def kinds(self) -> list[ImageKind]:
        return [kind for kind, _ in self.attempts]

    async def generate_image(
        self,
        photos: Sequence[Photo],
        instruction: str,
        kind: ImageKind,
        variation: int,
    ) -> bytes:
        self.attempts.append((kind, variation))
        self.instructions.append(instruction)
        self.photo_batches.append(tuple(photos))

        if variation in self.stall_variations:
            await asyncio.sleep(self.stall_seconds)

        if variation in self.fail_variations and (
            self.fail_times is None or self.attempts_for(variation) <= self.fail_times
        ):
            raise ProviderFailure(self.failure_reason)

        if variation in self.undecodable_variations:
            self.completed.append((kind, variation))
            return b"this is not an image at all"

        self.completed.append((kind, variation))
        return self.image
