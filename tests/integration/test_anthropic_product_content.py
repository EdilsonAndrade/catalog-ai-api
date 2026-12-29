"""Integration: the adapter's boundary with the Anthropic SDK (User Story 1).

The one place in this service that speaks a provider's language, tested against a stubbed SDK
client rather than the real one -- Principle III forbids a live model here, and the single live
test lives in `tests/live/`.

The SDK is substituted by monkeypatching the `AsyncAnthropic` name in the adapter's own module,
so the adapter builds its client the way it really does -- lazily, with the real keyword
arguments -- and the stub records what it was handed. Injecting a client through a constructor
argument would have tested a seam production never uses, and would have hidden the two things
most worth asserting here: that `max_retries=0` is passed, and that no sampling parameter is.

What is checked is the translation, in both directions: Portuguese tool fields to domain shapes,
photo order to content-block order, and every stop reason that is not `tool_use` to a
`ProviderFailure` that says nothing about the provider.
"""

import base64
from collections.abc import AsyncIterator, Iterator
from typing import Any, ClassVar

import pytest

from catalog_ai.application.errors import SAFE_FAILURE_MESSAGE, ProviderFailure
from catalog_ai.application.ports import ProductContentLlmPort
from catalog_ai.domain.product_content import DimensionSource, Photo, Titles
from catalog_ai.infrastructure.anthropic_llm import FACTS_TOOL_NAME, AnthropicLlm
from catalog_ai.infrastructure.settings import Settings

pytestmark = pytest.mark.anyio

JPEG = b"\xff\xd8\xff\xe0" + b"first photo"
PNG = b"\x89PNG\r\n\x1a\n" + b"second photo"

TITLES = Titles(short="Suporte de Headset", long="Suporte de Headset Impresso em 3D")

WELL_FORMED_TOOL_INPUT: dict[str, Any] = {
    "titulo_curto": "Suporte de Headset Preto Fosco Impresso em 3D",
    "titulo_longo": "Suporte de Headset em Impressão 3D Preto Fosco — Encaixe Universal",
    "dimensoes": {
        "comprimento_cm": 20,
        "largura_cm": 15,
        "altura_cm": 10,
        "origem": "photo_estimate",
    },
    "objecoes": [
        {"objecao": "Aguenta um headset pesado?", "resposta": "A base larga sustenta sem tombar."},
        {"objecao": "O plástico risca o fone?", "resposta": "A área de apoio é lisa."},
        {"objecao": "Serve no meu modelo?", "resposta": "O encaixe é aberto."},
    ],
}

LEAKY_PROVIDER_ERROR = (
    "500 at https://api.anthropic.com/v1/messages (ANTHROPIC_API_KEY=sk-ant-real)"
)


# ---------------------------------------------------------------------------------------
# The stubbed SDK
#
# Configured through class attributes rather than per instance, because the adapter builds its
# client on first use: a test has to say what the provider will answer before the call that
# creates the client. Reset by the autouse fixture below.
# ---------------------------------------------------------------------------------------


class _Block:
    """A content block as the adapter reads it: a `type`, and whatever that type carries."""

    def __init__(self, block_type: str, **fields: Any) -> None:
        self.type = block_type
        for key, value in fields.items():
            setattr(self, key, value)


class _Message:
    def __init__(self, stop_reason: str | None, content: list[_Block]) -> None:
        self.stop_reason = stop_reason
        self.content = content


def _tool_use_message(tool_input: dict[str, Any]) -> _Message:
    return _Message("tool_use", [_Block("tool_use", name=FACTS_TOOL_NAME, input=tool_input)])


class _StreamContext:
    def __init__(self, chunks: tuple[str, ...], fail_after: int | None) -> None:
        self._chunks = chunks
        self._fail_after = fail_after

    async def __aenter__(self) -> "_StreamContext":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    @property
    async def text_stream(self) -> AsyncIterator[str]:
        for sent, chunk in enumerate(self._chunks):
            if self._fail_after is not None and sent == self._fail_after:
                raise RuntimeError("the connection dropped")
            yield chunk


class _Messages:
    def __init__(self, client: "_StubClient") -> None:
        self._client = client

    async def create(self, **kwargs: Any) -> _Message:
        self._client.create_kwargs.append(kwargs)
        if _StubClient.create_error is not None:
            raise _StubClient.create_error
        return _StubClient.message

    def stream(self, **kwargs: Any) -> _StreamContext:
        self._client.stream_kwargs.append(kwargs)
        return _StreamContext(_StubClient.chunks, _StubClient.fail_after_chunks)


class _StubClient:
    """Stands in for `AsyncAnthropic`, recording every call and returning canned answers."""

    instances: ClassVar[list["_StubClient"]] = []
    message: ClassVar[_Message] = _tool_use_message(WELL_FORMED_TOOL_INPUT)
    create_error: ClassVar[Exception | None] = None
    chunks: ClassVar[tuple[str, ...]] = ("Suporte de headset ", "impresso em 3D.")
    fail_after_chunks: ClassVar[int | None] = None

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs = kwargs
        self.create_kwargs: list[dict[str, Any]] = []
        self.stream_kwargs: list[dict[str, Any]] = []
        self.messages = _Messages(self)
        _StubClient.instances.append(self)


@pytest.fixture(autouse=True)
def _stub_the_sdk(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    _StubClient.instances = []
    _StubClient.message = _tool_use_message(WELL_FORMED_TOOL_INPUT)
    _StubClient.create_error = None
    _StubClient.chunks = ("Suporte de headset ", "impresso em 3D.")
    _StubClient.fail_after_chunks = None
    monkeypatch.setattr("catalog_ai.infrastructure.anthropic_llm.AsyncAnthropic", _StubClient)
    yield
    _StubClient.instances = []


@pytest.fixture
def adapter() -> AnthropicLlm:
    """The real adapter with a credential present, so it actually builds its client."""
    return AnthropicLlm(Settings(_env_file=None, ANTHROPIC_API_KEY="sk-ant-not-a-real-key"))


@pytest.fixture
def photos() -> list[Photo]:
    return [
        Photo(index=0, media_type="image/jpeg", data=JPEG),
        Photo(index=1, media_type="image/png", data=PNG),
    ]


def _client() -> _StubClient:
    assert len(_StubClient.instances) == 1, "the adapter must build exactly one client"
    return _StubClient.instances[0]


# ---------------------------------------------------------------------------------------
# The facts call
# ---------------------------------------------------------------------------------------


async def test_the_adapter_satisfies_the_product_content_port() -> None:
    """Structurally, without inheriting from it -- which is what lets the fake substitute."""
    assert isinstance(AnthropicLlm(Settings(_env_file=None)), ProductContentLlmPort)


async def test_the_tool_input_maps_onto_the_domain_shapes(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    facts = await adapter.draft_product_facts(photos, "A segunda foto tem uma trena.")

    # Portuguese on the provider's side, the contract's English snake_case on ours. The wire
    # never sees a Portuguese field name and neither does the domain.
    assert facts.titles.short == WELL_FORMED_TOOL_INPUT["titulo_curto"]
    assert facts.titles.long == WELL_FORMED_TOOL_INPUT["titulo_longo"]
    assert facts.dimensions.length_cm == 20
    assert facts.dimensions.width_cm == 15
    assert facts.dimensions.height_cm == 10
    assert facts.dimensions.source is DimensionSource.PHOTO_ESTIMATE
    assert [(item.objection, item.answer) for item in facts.objections] == [
        ("Aguenta um headset pesado?", "A base larga sustenta sem tombar."),
        ("O plástico risca o fone?", "A área de apoio é lisa."),
        ("Serve no meu modelo?", "O encaixe é aberto."),
    ]


async def test_the_photos_are_sent_in_the_order_received_before_the_text(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    await adapter.draft_product_facts(photos, "A segunda foto tem uma trena.")

    blocks = _client().create_kwargs[0]["messages"][0]["content"]
    assert [block["type"] for block in blocks] == ["image", "image", "text"]

    # The media type sent is the one the service verified from the bytes, never a declared one,
    # and the data is base64 -- encoded here, because base64 is a transport concern.
    assert blocks[0]["source"]["media_type"] == "image/jpeg"
    assert base64.b64decode(blocks[0]["source"]["data"]) == JPEG
    assert blocks[1]["source"]["media_type"] == "image/png"
    assert base64.b64decode(blocks[1]["source"]["data"]) == PNG

    # The note reaches the model, so "a segunda foto" has something to refer to.
    assert "A segunda foto tem uma trena." in blocks[2]["text"]


async def test_the_facts_call_declares_the_strict_tool_and_no_sampling_parameter(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    await adapter.draft_product_facts(photos, "")

    # max_retries=0: the SDK retries twice by default, which would silently triple the wall
    # clock that the 30-second limit exists to bound (research.md §7).
    assert _client().init_kwargs["max_retries"] == 0

    sent = _client().create_kwargs[0]
    tool = sent["tools"][0]
    assert tool["name"] == FACTS_TOOL_NAME
    assert tool["strict"] is True
    assert tool["input_schema"]["additionalProperties"] is False
    assert set(tool["input_schema"]["required"]) == {
        "titulo_curto",
        "titulo_longo",
        "dimensoes",
        "objecoes",
    }

    # `tool_choice` is left at its default: forcing a call returns a 400 on these models, so the
    # prompt names the tool and "no tool call" is treated as an invalid answer (below).
    assert "tool_choice" not in sent

    # temperature, top_p and top_k are rejected by these models (research.md §2).
    assert not {"temperature", "top_p", "top_k"} & sent.keys()

    assert sent["system"], "the versioned prompt file must reach the provider"


async def test_an_absent_note_still_sends_a_usable_text_block(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    """An empty text block is rejected by the API, and silence is information in itself."""
    await adapter.draft_product_facts(photos, "")

    text = _client().create_kwargs[0]["messages"][0]["content"][-1]["text"]
    assert text.strip()


@pytest.mark.parametrize(
    "stop_reason", ["schema_enforcement_failed", "refusal", "max_tokens", "end_turn", None]
)
async def test_any_stop_reason_but_tool_use_is_a_provider_failure(
    adapter: AnthropicLlm, photos: list[Photo], stop_reason: str | None
) -> None:
    """A strict-schema run can end at HTTP 200 with an answer that must not be trusted."""
    _StubClient.message = _Message(
        stop_reason, [_Block("tool_use", name=FACTS_TOOL_NAME, input=WELL_FORMED_TOOL_INPUT)]
    )

    with pytest.raises(ProviderFailure) as caught:
        await adapter.draft_product_facts(photos, "")

    assert str(caught.value) == SAFE_FAILURE_MESSAGE
    assert str(stop_reason) in caught.value.reason


async def test_an_answer_with_no_tool_call_is_a_provider_failure(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    _StubClient.message = _Message("tool_use", [_Block("text", text="Claro! Aqui vai...")])

    with pytest.raises(ProviderFailure):
        await adapter.draft_product_facts(photos, "")


async def test_a_height_alone_is_parsed_as_a_height_alone(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    """Amended 2026-12-29: this used to be a provider failure, and it is the commonest answer.

    A seller writing "este produto tem 20cm de altura" gives the model one dimension and no
    way to invent the other two honestly. Refusing the whole answer threw away the measurement
    the seller had actually typed.
    """
    _StubClient.message = _tool_use_message(
        {
            **WELL_FORMED_TOOL_INPUT,
            "dimensoes": {
                "comprimento_cm": None,
                "largura_cm": None,
                "altura_cm": 10,
                "origem": "photo_estimate",
            },
        }
    )

    facts = await adapter.draft_product_facts(photos, "")

    assert facts.dimensions.height_cm == 10
    assert (facts.dimensions.length_cm, facts.dimensions.width_cm) == (None, None)
    assert facts.dimensions.established is True


async def test_a_tool_input_that_breaks_the_domain_rules_is_a_provider_failure(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    """A source claiming to know while reporting nothing is what `Dimensions` still refuses."""
    _StubClient.message = _tool_use_message(
        {
            **WELL_FORMED_TOOL_INPUT,
            "dimensoes": {
                "comprimento_cm": None,
                "largura_cm": None,
                "altura_cm": None,
                "origem": "photo_estimate",
            },
        }
    )

    with pytest.raises(ProviderFailure):
        await adapter.draft_product_facts(photos, "")


async def test_a_tool_input_missing_a_field_is_a_provider_failure(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    """`strict` is a request to a generator, not a validator of record."""
    incomplete = {key: value for key, value in WELL_FORMED_TOOL_INPUT.items() if key != "objecoes"}
    _StubClient.message = _tool_use_message(incomplete)

    with pytest.raises(ProviderFailure):
        await adapter.draft_product_facts(photos, "")


async def test_an_sdk_error_becomes_a_provider_failure_that_leaks_nothing(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    _StubClient.create_error = RuntimeError(LEAKY_PROVIDER_ERROR)

    with pytest.raises(ProviderFailure) as caught:
        await adapter.draft_product_facts(photos, "")

    assert str(caught.value) == SAFE_FAILURE_MESSAGE
    assert "ANTHROPIC_API_KEY" not in caught.value.message
    assert "api.anthropic.com" not in caught.value.message
    # The engineer's half is kept, for the log and for nowhere else.
    assert "api.anthropic.com" in caught.value.reason


async def test_a_missing_credential_is_a_provider_failure_not_a_crash(
    photos: list[Photo],
) -> None:
    """quickstart step 10: no key configured must be answerable as 502, never a traceback."""
    adapter = AnthropicLlm(Settings(_env_file=None))

    with pytest.raises(ProviderFailure) as caught:
        await adapter.draft_product_facts(photos, "")

    assert str(caught.value) == SAFE_FAILURE_MESSAGE
    assert "ANTHROPIC_API_KEY" in caught.value.reason


# ---------------------------------------------------------------------------------------
# The description call
# ---------------------------------------------------------------------------------------


async def test_the_description_is_yielded_in_the_pieces_the_provider_produced(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    chunks = [chunk async for chunk in adapter.stream_description(photos, "uma nota", TITLES)]

    assert chunks == ["Suporte de headset ", "impresso em 3D."]

    sent = _client().stream_kwargs[0]
    assert [block["type"] for block in sent["messages"][0]["content"]] == [
        "image",
        "image",
        "text",
    ]
    assert "tools" not in sent, "the description call takes no tool and no schema"
    assert not {"temperature", "top_p", "top_k"} & sent.keys()
    # The already-fitted titles go in as context, so the prose and the titles agree.
    assert TITLES.short in sent["messages"][0]["content"][-1]["text"]
    assert TITLES.long in sent["messages"][0]["content"][-1]["text"]


async def test_a_failure_part_way_through_the_stream_is_a_provider_failure(
    adapter: AnthropicLlm, photos: list[Photo]
) -> None:
    _StubClient.fail_after_chunks = 1
    seen: list[str] = []

    with pytest.raises(ProviderFailure) as caught:
        async for chunk in adapter.stream_description(photos, "", TITLES):
            seen.append(chunk)

    assert seen == ["Suporte de headset "], "what arrived before the failure was delivered"
    assert str(caught.value) == SAFE_FAILURE_MESSAGE
