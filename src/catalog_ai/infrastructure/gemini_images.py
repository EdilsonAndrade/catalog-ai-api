"""The Gemini adapter: the one place this service asks for an image.

A second provider beside the Anthropic adapter, not a replacement for it. Claude produces no
images, so the feature that generates product photographs cannot reuse it; everything textual
still goes through `anthropic_llm.py` and is untouched by this module.

This is the only module that imports `google.genai`; the guard in
tests/unit/test_architecture.py keeps it so, which is what makes the fallback position in
research.md §1 real -- if the model drifts on the product, the provider changes behind the port
by editing this file alone.

It satisfies `ProductImageLlmPort` and returns the provider's **raw bytes**. Squaring, resizing
and getting under the byte ceiling are this service's promises and happen in `image_pipeline.py`:
a provider's idea of "square" must never become the contract's.
"""

import logging
import time
from collections.abc import Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from catalog_ai.application.errors import ImageProviderFailure
from catalog_ai.domain.product_content import Photo
from catalog_ai.domain.product_image import ImageKind
from catalog_ai.infrastructure.prompts import (
    MEASURE_IMAGE_PROMPT,
    SCENE_IMAGE_PROMPT,
    load_prompt,
)
from catalog_ai.infrastructure.settings import Settings

logger = logging.getLogger(__name__)

PROMPT_BY_KIND = {
    ImageKind.SCENE: SCENE_IMAGE_PROMPT,
    ImageKind.MEASUREMENT: MEASURE_IMAGE_PROMPT,
}
"""Which versioned prompt file instructs which kind of image (Principle III)."""

SQUARE_ASPECT_RATIO = "1:1"
"""Requested, never relied on.

research.md §1 records this setting being ignored on at least one model, and the pipeline
normalises the shape regardless. Sending it costs nothing and helps when it is honoured.
"""


class GeminiImages:
    """Generates one image of a real product per call, from the seller's own photographs.

    Constructed once per request by `api/dependencies.py`, like the Anthropic adapter. The
    client is built lazily, so a service with no image credential configured still starts,
    still answers `/health` and still generates text -- the absence only becomes an error if
    something actually asks for an image (FR-028).
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: genai.Client | None = None

    def _ensure_client(self) -> genai.Client:
        """The SDK client, built on first use.

        Raises:
            ImageProviderFailure: no credential is configured. Reported as a provider failure
                rather than a crash, because by the time a request asks for an image the
                storefront has already been told whether images are available -- so arriving
                here with no key means something ignored that, and the seller still deserves a
                readable answer.
        """
        if self._client is not None:
            return self._client

        key = self._settings.gemini_api_key
        if key is None or not key.get_secret_value():
            raise ImageProviderFailure("no image provider credential is configured")

        self._client = genai.Client(api_key=key.get_secret_value())
        return self._client

    async def generate_image(
        self,
        photos: Sequence[Photo],
        instruction: str,
        kind: ImageKind,
        variation: int,
    ) -> bytes:
        """One image from the provider, as it returned it. See `ProductImageLlmPort`.

        Every photograph is attached, in the order it arrived, because the prompt asks the model
        to work from the clearest full view among them (FR-011) -- a judgement it can only make
        if it sees them all. The order matters for the same reason it does in the text calls: a
        note may refer to "the second photo".

        Raises:
            ImageProviderFailure: the provider errored, refused, or answered without an image.
        """
        client = self._ensure_client()
        model = self._settings.image_model
        prompt = load_prompt(PROMPT_BY_KIND[kind])

        contents: list[types.Part] = [
            types.Part.from_bytes(data=photo.data, mime_type=photo.media_type) for photo in photos
        ]
        contents.append(types.Part.from_text(text=self._instruction_text(instruction, variation)))

        logger.info(
            "image request: model=%s, kind=%s, variation=%d, photos=%d, instruction_length=%d",
            model,
            kind.value,
            variation,
            len(photos),
            # The instruction's *length*, never its text: what the seller wrote about their own
            # product is theirs, and a log is read by more people than a response body is.
            len(instruction),
        )

        call_started = time.monotonic()
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=contents,  # type: ignore[arg-type]
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio=SQUARE_ASPECT_RATIO),
                ),
            )
        except genai_errors.APIError as exc:
            # `exc` can carry a request id, a URL or the key itself. It goes to `reason`, which
            # is logged; the seller sees the fixed sentence in `message`.
            raise ImageProviderFailure(f"the image provider failed: {exc}") from exc

        return self._only_image_in(response, kind, variation, time.monotonic() - call_started)

    def _instruction_text(self, instruction: str, variation: int) -> str:
        """What the model is asked for this particular image.

        The seller's note is passed through verbatim, deliberately: the prompt file tells the
        model to follow it only as far as it concerns the surroundings and to ignore anything
        asking for the product itself to change (FR-014). Pre-filtering the note here would be a
        worse version of that judgement, and would also silently drop scene wording we failed to
        recognise.

        The variation number is stated so each image of a set gets a different scene (FR-015)
        without this module holding a list of scenes -- which would be a creative decision in
        logic rather than in the versioned prompt.
        """
        if instruction:
            return (
                f"Observação do vendedor sobre o produto: {instruction}\n\n"
                f"Gere a imagem número {variation + 1} do conjunto, com um ambiente diferente "
                "das demais."
            )
        return (
            f"Gere a imagem número {variation + 1} do conjunto, com um ambiente diferente das "
            "demais. O vendedor não descreveu nenhuma cena, então use um fundo de ambiente "
            "neutro e limpo."
        )

    def _only_image_in(
        self,
        response: types.GenerateContentResponse,
        kind: ImageKind,
        variation: int,
        elapsed: float,
    ) -> bytes:
        """The image bytes out of the response, or a provider failure.

        An answer with no image part is a failure rather than an empty result: the model
        sometimes replies with text explaining why it declined, and treating that as "zero
        images" would hide a refusal behind a count.

        Raises:
            ImageProviderFailure: no candidate, no parts, or no inline image data.
        """
        for candidate in response.candidates or ():
            for part in (candidate.content.parts if candidate.content else None) or ():
                blob = part.inline_data
                if blob is not None and blob.data:
                    logger.info(
                        "image received: kind=%s, variation=%d, bytes=%d, mime=%s, took=%.2fs",
                        kind.value,
                        variation,
                        len(blob.data),
                        blob.mime_type,
                        elapsed,
                    )
                    return blob.data

        raise ImageProviderFailure(
            f"the image provider answered without an image "
            f"(kind={kind.value}, variation={variation}, "
            f"finish_reason={self._first_finish_reason(response)})"
        )

    @staticmethod
    def _first_finish_reason(response: types.GenerateContentResponse) -> str:
        """The provider's own word for why it stopped, for the log.

        Worth capturing: a safety refusal and a quota error look identical from the outside
        otherwise, and they need very different responses from whoever is reading the log.
        """
        for candidate in response.candidates or ():
            if candidate.finish_reason is not None:
                return str(candidate.finish_reason)
        return "unknown"
