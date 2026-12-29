"""The Anthropic adapter: the one place this service talks to a model provider.

It satisfies two ports. `LlmPort` is the one text call `GET /health`'s feature introduced;
`ProductContentLlmPort` is the pair of calls behind `POST /v1/product-content`. Both live here
because Principle III allows exactly one adapter per provider: the SDK, the tool schema, the
Portuguese field names and the base64 encoding are all sealed inside this module, and nothing
above it knows the provider exists.

The product-content half runs on `AsyncAnthropic` and raises `ProviderFailure` for everything
that can go wrong, because that is the only failure its port promises. The provider's own words
go into `ProviderFailure.reason`, which is for the log; the seller sees a fixed sentence.
"""

import base64
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any, cast

from anthropic import Anthropic, AsyncAnthropic
from anthropic.types import (
    Base64ImageSourceParam,
    ImageBlockParam,
    MessageParam,
    TextBlockParam,
    ToolParam,
)

from catalog_ai.application.errors import ProviderFailure
from catalog_ai.domain.product_content import (
    Dimensions,
    DimensionSource,
    DraftTitles,
    Objection,
    Photo,
    ProductFacts,
    Titles,
)
from catalog_ai.infrastructure.prompts import DESCRIPTION_PROMPT, FACTS_PROMPT, load_prompt
from catalog_ai.infrastructure.settings import Settings

logger = logging.getLogger(__name__)

MAX_TOKENS = 1024
"""The text call behind `GET /health`'s feature. Unrelated to the two below."""

FACTS_MAX_TOKENS = 16_000
DESCRIPTION_MAX_TOKENS = 64_000

FACTS_TOOL_NAME = "registrar_conteudo_do_produto"
"""Fixed by `specs/003-product-content-generation/contracts/facts-tool-schema.md`.

The prompt file names this tool and the schema below mirrors that document field for field; a
change to either without the other is the kind of silent drift the contract exists to prevent.
"""

_DIMENSION_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "comprimento_cm": {"type": ["number", "null"]},
        "largura_cm": {"type": ["number", "null"]},
        "altura_cm": {"type": ["number", "null"]},
        "origem": {"type": "string", "enum": ["prompt", "photo_estimate", "unknown"]},
    },
    "required": ["comprimento_cm", "largura_cm", "altura_cm", "origem"],
    "additionalProperties": False,
}

_OBJECTIONS_SCHEMA: dict[str, object] = {
    "type": "array",
    # `minItems`/`maxItems` are deliberately absent, and the range is stated in prose instead.
    # A strict tool rejects the request outright with "For 'array' type, 'minItems' values other
    # than 0 or 1 are not supported", so declaring 3..5 here does not tighten the schema -- it
    # makes every call a 400. The count is asked for in words and enforced by the use case,
    # which retries once and then fails (FR-016). See contracts/facts-tool-schema.md.
    "description": "De 3 a 5 objeções. Menos de 3 ou mais de 5 faz a resposta ser recusada.",
    "items": {
        "type": "object",
        "properties": {
            "objecao": {"type": "string"},
            "resposta": {"type": "string"},
        },
        "required": ["objecao", "resposta"],
        "additionalProperties": False,
    },
}

FACTS_TOOL: ToolParam = {
    "name": FACTS_TOOL_NAME,
    "strict": True,
    "description": (
        "Registra o conteúdo gerado para o anúncio: os dois títulos, as dimensões e as objeções. "
        "Chame esta ferramenta uma única vez, com todos os campos preenchidos."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "titulo_curto": {
                "type": "string",
                "description": (
                    "Título para o Mercado Livre, em português do Brasil, orientado a busca: "
                    "começa pelos termos que o comprador digitaria (o que é o produto, material, "
                    "atributo que o distingue). Até 60 caracteres."
                ),
            },
            "titulo_longo": {
                "type": "string",
                "description": "Título para a Shopee, mesmas regras, até 120 caracteres.",
            },
            "dimensoes": _DIMENSION_SCHEMA,
            "objecoes": _OBJECTIONS_SCHEMA,
        },
        "required": ["titulo_curto", "titulo_longo", "dimensoes", "objecoes"],
        "additionalProperties": False,
    },
}

_NO_NOTE_TEXT = "O vendedor não escreveu nenhuma nota. Trabalhe apenas com o que as fotos mostram."
"""Sent in place of an empty note.

An empty text block is rejected by the API, and "the seller said nothing" is information the
model needs anyway: it is the difference between `unknown` dimensions and an estimate.
"""

_NOTE_HEADER = "Nota do vendedor:"


class AnthropicLlm:
    """Satisfies `LlmPort` and `ProductContentLlmPort` by calling the Anthropic Messages API.

    Both clients are built on first use rather than in `__init__`, so importing this module and
    starting the service need no credential. That is what lets the whole test suite, and a bare
    `uv sync`, work with nothing configured.

    The async client is built with `max_retries=0`: the SDK retries twice by default, which
    would silently triple the wall clock that `FIRST_RESULT_TIMEOUT_SECONDS` exists to bound,
    and the one retry this feature wants is the objection-count retry, at the level where it
    means something.

    `generate_text` is deliberately unexercised by the automated suite: no test may call a live
    model. It is verified by hand -- see quickstart.md step 9. The two product-content methods
    are exercised against a stubbed SDK client in
    tests/integration/test_anthropic_product_content.py.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Anthropic | None = None
        self._async_client: AsyncAnthropic | None = None

    # -- LlmPort ----------------------------------------------------------------------

    def _api_key(self) -> str:
        key = self._settings.anthropic_api_key
        if key is None or not key.get_secret_value():
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured, so the model provider cannot be "
                "reached. GET /health reports this as anthropic_api_key_configured=false."
            )
        return key.get_secret_value()

    def _get_client(self) -> Anthropic:
        if self._client is None:
            self._client = Anthropic(api_key=self._api_key())
        return self._client

    def generate_text(self, prompt: str) -> str:
        """Send `prompt` to the configured model and return its text response."""
        messages: list[MessageParam] = [{"role": "user", "content": prompt}]
        message = self._get_client().messages.create(
            model=self._settings.model,
            max_tokens=MAX_TOKENS,
            messages=messages,
        )
        parts: list[str] = []
        for block in message.content:
            if block.type == "text":
                parts.append(block.text)
        return "".join(parts)

    # -- ProductContentLlmPort ----------------------------------------------------------

    def _get_async_client(self) -> AsyncAnthropic:
        if self._async_client is None:
            self._async_client = AsyncAnthropic(api_key=self._api_key(), max_retries=0)
        return self._async_client

    async def draft_product_facts(self, photos: Sequence[Photo], note: str) -> ProductFacts:
        """Everything but the description, as one strict tool call.

        Raises:
            ProviderFailure: the provider failed, refused, ran out of tokens, called no tool,
                or answered with an input the domain's own rules reject.
        """
        logger.info(
            "facts call starting: model=%s, photos=%d, bytes=%d, note_length=%d",
            self._settings.model,
            len(photos),
            sum(len(photo.data) for photo in photos),
            # Length only. The seller's own words about their own product are not log material.
            len(note),
        )
        try:
            client = self._get_async_client()
            message = await client.messages.create(
                model=self._settings.model,
                max_tokens=FACTS_MAX_TOKENS,
                system=load_prompt(FACTS_PROMPT),
                tools=[FACTS_TOOL],
                messages=[{"role": "user", "content": _user_content(photos, note)}],
            )
        except ProviderFailure:
            raise
        except Exception as exc:  # noqa: BLE001 -- the port promises ProviderFailure alone
            raise ProviderFailure(f"the facts call failed: {exc!r}") from exc

        # `stop_reason` is checked before the tool input is read, never after. A strict-schema
        # run can end at HTTP 200 with `schema_enforcement_failed`, `refusal` or `max_tokens`,
        # and in each of those the tool_use block must not be trusted (research.md §2).
        if message.stop_reason != "tool_use":
            raise ProviderFailure(
                f"the facts call stopped with stop_reason={message.stop_reason!r} "
                "instead of 'tool_use'"
            )

        tool_input = _first_tool_input(message.content)
        if tool_input is None:
            raise ProviderFailure(
                f"the facts call returned no {FACTS_TOOL_NAME!r} tool call to read"
            )

        facts = _facts_from_tool_input(tool_input)
        logger.info(
            "facts call answered: dimension source=%s, objections=%d",
            facts.dimensions.source.value,
            len(facts.objections),
        )
        return facts

    async def stream_description(
        self, photos: Sequence[Photo], note: str, titles: Titles
    ) -> AsyncIterator[str]:
        """The description, in the pieces the provider produces it in.

        Raises:
            ProviderFailure: the provider failed before or part-way through the text.
        """
        logger.info(
            "description call starting: model=%s, photos=%d, note_length=%d",
            self._settings.model,
            len(photos),
            len(note),
        )
        try:
            client = self._get_async_client()
            async with client.messages.stream(
                model=self._settings.model,
                max_tokens=DESCRIPTION_MAX_TOKENS,
                system=load_prompt(DESCRIPTION_PROMPT),
                messages=[{"role": "user", "content": _user_content(photos, note, titles)}],
            ) as stream:
                async for text in stream.text_stream:
                    yield text
        except ProviderFailure:
            raise
        except Exception as exc:  # noqa: BLE001 -- the port promises ProviderFailure alone
            raise ProviderFailure(f"the description call failed: {exc!r}") from exc


# --------------------------------------------------------------------------------------
# Translation: domain shapes out to the provider's request, and its answer back again.
# This is the only module where a Portuguese field name or a base64 string exists.
# --------------------------------------------------------------------------------------


def _user_content(
    photos: Sequence[Photo], note: str, titles: Titles | None = None
) -> list[ImageBlockParam | TextBlockParam]:
    """The one user message: every photo in received order, then the text.

    Order matters twice over. The photos come before the text because the note refers to them,
    and they keep the order they arrived in because the note may say "a segunda foto" (FR-007).
    """
    blocks: list[ImageBlockParam | TextBlockParam] = []
    for photo in photos:
        source: Base64ImageSourceParam = {
            "type": "base64",
            # The domain only ever builds a `Photo` with one of the three accepted types, all
            # of which the SDK accepts; the cast narrows `str` to that literal and asserts it.
            "media_type": cast(Any, photo.media_type),
            "data": base64.b64encode(photo.data).decode("ascii"),
        }
        blocks.append({"type": "image", "source": source})

    blocks.append({"type": "text", "text": _user_text(len(photos), note, titles)})
    return blocks


def _user_text(photo_count: int, note: str, titles: Titles | None) -> str:
    lines = [f"Fotos enviadas: {photo_count}, na ordem em que o vendedor as enviou."]
    lines.append(f"{_NOTE_HEADER}\n{note}" if note else _NO_NOTE_TEXT)
    if titles is not None:
        lines.append(
            "Títulos já entregues ao vendedor, com os quais a descrição precisa concordar:\n"
            f"- curto: {titles.short}\n"
            f"- longo: {titles.long}"
        )
    return "\n\n".join(lines)


def _first_tool_input(content: Sequence[Any]) -> dict[str, Any] | None:
    """The input of the first `tool_use` block that is the tool we asked for.

    Returns None rather than raising, so the caller phrases the failure: a model that answered
    in prose, or called some other tool, is an unreadable answer and not a crash.
    """
    for block in content:
        if getattr(block, "type", None) == "tool_use" and block.name == FACTS_TOOL_NAME:
            return cast(dict[str, Any], block.input)
    return None


def _facts_from_tool_input(tool_input: dict[str, Any]) -> ProductFacts:
    """Map the tool's Portuguese fields onto the contract's English `snake_case` ones.

    The mapping table is `contracts/facts-tool-schema.md`. Every failure here -- a missing
    field, a wrong type, a half-filled set of measurements that `Dimensions` refuses -- is one
    thing: an answer that cannot be read. `strict` is a request to a generator, not a validator
    of record, so this is where it is actually checked.
    """
    try:
        dimensions = tool_input["dimensoes"]
        return ProductFacts(
            titles=DraftTitles(
                short=tool_input["titulo_curto"],
                long=tool_input["titulo_longo"],
            ),
            dimensions=Dimensions(
                length_cm=dimensions["comprimento_cm"],
                width_cm=dimensions["largura_cm"],
                height_cm=dimensions["altura_cm"],
                source=DimensionSource(dimensions["origem"]),
            ),
            objections=[
                Objection(objection=item["objecao"], answer=item["resposta"])
                for item in tool_input["objecoes"]
            ],
        )
    except ProviderFailure:
        raise
    except Exception as exc:  # noqa: BLE001 -- any unreadable answer is one failure
        raise ProviderFailure(f"the facts tool input could not be read: {exc!r}") from exc
