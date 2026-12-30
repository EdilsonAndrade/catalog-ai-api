"""Integration test: the Gemini adapter against a stubbed SDK client.

Crosses a boundary, so Principle II asks for an integration test; calls no live model, so
Principle III is satisfied. The SDK is stubbed at `genai.Client`, which is the seam the adapter
itself uses, so everything above it -- the prompt file, the model id from settings, the photo
order, the response reading -- is the real code under test.

What matters here is not that the SDK was called, but *what it was called with*: the versioned
prompt rather than a string, the configured model rather than a literal, and every photograph in
the order it arrived.
"""

import logging
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from google.genai import errors as genai_errors
from google.genai import types

from catalog_ai.application.errors import ImageProviderFailure
from catalog_ai.domain.product_content import Photo
from catalog_ai.domain.product_image import ImageKind
from catalog_ai.infrastructure.gemini_images import GeminiImages
from catalog_ai.infrastructure.prompts import (
    MEASURE_IMAGE_PROMPT,
    SCENE_IMAGE_PROMPT,
    load_prompt,
)
from catalog_ai.infrastructure.settings import DEFAULT_IMAGE_MODEL, Settings
from tests.fakes import tiny_png

pytestmark = pytest.mark.anyio

IMAGE_BYTES = b"\xff\xd8\xff-pretend-jpeg"


class _StubModels:
    """Stands in for `client.aio.models`, recording every call."""

    def __init__(self, responder: Callable[[], types.GenerateContentResponse]) -> None:
        self._responder = responder
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> types.GenerateContentResponse:
        self.calls.append(kwargs)
        return self._responder()


class _StubClient:
    def __init__(self, models: _StubModels, api_key: str) -> None:
        self.aio = type("_Aio", (), {"models": models})()
        self.api_key = api_key


def _response_with_image(data: bytes = IMAGE_BYTES) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=[types.Part(inline_data=types.Blob(data=data, mime_type="image/png"))],
                )
            )
        ]
    )


def _response_without_image() -> types.GenerateContentResponse:
    """What a refusal looks like: text explaining itself, and no picture."""
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=[types.Part(text="Não posso gerar essa imagem.")],
                ),
                finish_reason=types.FinishReason.SAFETY,
            )
        ]
    )


@pytest.fixture
def install_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., _StubModels]:
    """Replace `genai.Client` inside the adapter's own module and hand back the recorder."""

    def _install(
        responder: Callable[[], types.GenerateContentResponse] = _response_with_image,
    ) -> _StubModels:
        models = _StubModels(responder)
        monkeypatch.setattr(
            "catalog_ai.infrastructure.gemini_images.genai.Client",
            lambda api_key: _StubClient(models, api_key),
        )
        return models

    return _install


def _photos(count: int = 2) -> list[Photo]:
    return [
        Photo(index=index, media_type="image/png", data=tiny_png(colour=(index * 40, 10, 10)))
        for index in range(count)
    ]


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **{"GEMINI_API_KEY": "AIza-placeholder", **overrides})


async def test_an_image_comes_back_as_the_providers_own_bytes(
    install_stub: Callable[..., _StubModels],
) -> None:
    """The adapter returns raw provider bytes: normalising is the pipeline's job, not its."""
    install_stub()

    data = await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.SCENE, 0)

    assert data == IMAGE_BYTES


async def test_the_versioned_prompt_file_is_what_instructs_the_model(
    install_stub: Callable[..., _StubModels],
) -> None:
    """Principle III: the instruction is a file, never a string in logic.

    Asserted by equality with the file's own contents, so a prompt quietly inlined here would
    fail even if its wording happened to match.
    """
    models = install_stub()

    await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.SCENE, 0)

    config = models.calls[0]["config"]
    assert config.system_instruction == load_prompt(SCENE_IMAGE_PROMPT)


async def test_the_measurement_kind_uses_the_measurement_prompt(
    install_stub: Callable[..., _StubModels],
) -> None:
    """The two kinds forbid different things, so they must not share an instruction."""
    models = install_stub()

    await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.MEASUREMENT, 0)

    assert models.calls[0]["config"].system_instruction == load_prompt(MEASURE_IMAGE_PROMPT)
    assert load_prompt(MEASURE_IMAGE_PROMPT) != load_prompt(SCENE_IMAGE_PROMPT)


async def test_the_model_id_comes_from_configuration_and_never_from_a_literal(
    install_stub: Callable[..., _StubModels],
) -> None:
    """FR-038. Checked with a model id no default would produce."""
    models = install_stub()

    await GeminiImages(_settings(CATALOG_AI_IMAGE_MODEL="gemini-9-imaginary")).generate_image(
        _photos(), "", ImageKind.SCENE, 0
    )

    assert models.calls[0]["model"] == "gemini-9-imaginary"


async def test_every_photo_is_attached_in_the_order_it_arrived(
    install_stub: Callable[..., _StubModels],
) -> None:
    """FR-011 needs the model to see them all to pick the clearest, and a note may say "the
    second photo" -- so order is part of the request, not an incidental detail."""
    models = install_stub()
    photos = _photos(3)

    await GeminiImages(_settings()).generate_image(photos, "", ImageKind.SCENE, 0)

    sent: Sequence[types.Part] = models.calls[0]["contents"]
    attached = [part.inline_data.data for part in sent if part.inline_data is not None]
    assert attached == [photo.data for photo in photos]


async def test_the_sellers_note_reaches_the_model_unfiltered(
    install_stub: Callable[..., _StubModels],
) -> None:
    """FR-014: the prompt tells the model to ignore instructions about the product itself.

    Pre-filtering the note in code would be a worse version of that judgement, so the note goes
    through verbatim -- including the part asking for the product to change.
    """
    models = install_stub()
    note = "Deixe o produto azul e coloque numa mesa de madeira."

    await GeminiImages(_settings()).generate_image(_photos(), note, ImageKind.SCENE, 0)

    text = " ".join(
        part.text or "" for part in models.calls[0]["contents"] if part.inline_data is None
    )
    assert note in text


async def test_each_variation_asks_for_a_different_scene(
    install_stub: Callable[..., _StubModels],
) -> None:
    """FR-015: no two images of a set share a scene, and the variation is how the model knows."""
    models = install_stub()
    adapter = GeminiImages(_settings())

    for variation in range(3):
        await adapter.generate_image(_photos(), "", ImageKind.SCENE, variation)

    texts = [
        " ".join(part.text or "" for part in call["contents"] if part.inline_data is None)
        for call in models.calls
    ]
    assert len({text for text in texts}) == 3
    assert "diferente" in texts[0]


async def test_a_square_aspect_ratio_is_requested(
    install_stub: Callable[..., _StubModels],
) -> None:
    """Requested but never relied on; the pipeline normalises the shape regardless."""
    models = install_stub()

    await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.SCENE, 0)

    assert models.calls[0]["config"].image_config.aspect_ratio == "1:1"


async def test_a_provider_error_becomes_a_provider_failure(
    install_stub: Callable[..., _StubModels],
) -> None:
    """And the provider's own words stay in `reason`, which is logged, not in `message`."""

    def _raise() -> types.GenerateContentResponse:
        raise genai_errors.ServerError(500, {"message": "overloaded at https://host?key=AIza-sec"})

    install_stub(_raise)

    with pytest.raises(ImageProviderFailure) as caught:
        await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.SCENE, 0)

    assert "AIza-sec" not in caught.value.message
    assert "imagens" in caught.value.message.lower()


async def test_an_answer_without_an_image_is_a_failure_not_an_empty_result(
    install_stub: Callable[..., _StubModels],
) -> None:
    """A refusal arrives as text and no picture. Counting it as "zero images" would hide it."""
    install_stub(_response_without_image)

    with pytest.raises(ImageProviderFailure) as caught:
        await GeminiImages(_settings()).generate_image(_photos(), "", ImageKind.SCENE, 0)

    assert "without an image" in caught.value.reason
    # The provider's stop reason is captured, because a safety refusal and a quota error are
    # indistinguishable from the outside otherwise.
    assert "SAFETY" in caught.value.reason


async def test_no_credential_fails_before_any_call_is_made(
    install_stub: Callable[..., _StubModels],
) -> None:
    """FR-028's backstop. The panel is told images are unavailable, so reaching here means
    something ignored that -- and the seller still gets a readable answer."""
    models = install_stub()

    # Matched on `reason`, not on `str(exc)`: `ProviderFailure` makes `str(exc)` the *safe*
    # message on purpose, so that writing `str(exc)` into a response body leaks nothing.
    with pytest.raises(ImageProviderFailure) as caught:
        await GeminiImages(Settings(_env_file=None)).generate_image(
            _photos(), "", ImageKind.SCENE, 0
        )

    assert "no image provider credential" in caught.value.reason
    assert models.calls == []


async def test_the_client_is_built_once_and_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Three images a run is the default; three SDK clients would be waste."""
    built: list[str] = []
    models = _StubModels(_response_with_image)

    def _counting_client(api_key: str) -> _StubClient:
        built.append(api_key)
        return _StubClient(models, api_key)

    monkeypatch.setattr("catalog_ai.infrastructure.gemini_images.genai.Client", _counting_client)
    adapter = GeminiImages(_settings())

    for variation in range(3):
        await adapter.generate_image(_photos(), "", ImageKind.SCENE, variation)

    assert built == ["AIza-placeholder"]
    assert len(models.calls) == 3


# --------------------------------------------------------------------------------------
# T044: what the log says, and what it must never say. FR-029, Principle III.
# --------------------------------------------------------------------------------------

SECRET = "AIza-this-must-never-appear-anywhere"


async def test_the_log_records_the_run_without_recording_a_secret(
    install_stub: Callable[..., _StubModels],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """FR-029: inputs, outcome and timing -- and no credential, no note of the seller's.

    Asserted against the whole captured log rather than a chosen line, because a secret
    leaking from *any* line is the failure, including one added later.
    """
    caplog.set_level(logging.INFO)
    install_stub()
    note = "Suporte de headset preto fosco, com uma trena do lado."

    await GeminiImages(_settings(GEMINI_API_KEY=SECRET)).generate_image(
        _photos(), note, ImageKind.SCENE, 0
    )

    logged = caplog.text

    # What a reader needs in order to debug a run.
    assert "image request" in logged
    assert "image received" in logged
    assert DEFAULT_IMAGE_MODEL in logged
    assert "took=" in logged, "a per-image timing is what makes a slow provider visible"

    # What must never be in a log, which more people read than ever read a response body.
    assert SECRET not in logged
    assert note not in logged, "what the seller wrote about their own product is theirs"
    # Its length stands in for its text, which is enough to debug a malformed instruction.
    assert f"instruction_length={len(note)}" in logged


async def test_a_failing_run_logs_no_secret_either(
    install_stub: Callable[..., _StubModels],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The failure path is the one that tends to print more than it meant to."""
    caplog.set_level(logging.INFO)
    install_stub(_response_without_image)

    with pytest.raises(ImageProviderFailure):
        await GeminiImages(_settings(GEMINI_API_KEY=SECRET)).generate_image(
            _photos(), "", ImageKind.MEASUREMENT, 0
        )

    assert SECRET not in caplog.text
