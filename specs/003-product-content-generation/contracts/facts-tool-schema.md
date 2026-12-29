# Internal contract: the facts tool schema

**Feature**: `specs/003-product-content-generation` | **Date**: 2026-12-28

The first model call asks for everything except the description in one strict tool call. This file
fixes that tool's name and schema, so the prompt file, the adapter and the parsing tests all agree.
It is internal: nothing here reaches the storefront.

## Call shape

- `tools=[{ "name": "registrar_conteudo_do_produto", "strict": True, "input_schema": <below> }]`
- `tool_choice` is **left at its default `auto`**. Forcing a call returns a 400 on the current
  models; the prompt names the tool instead, and the use case treats "no tool call" as an invalid
  answer.
- The input is read **only** when `stop_reason == "tool_use"`. Any other stop — including
  `schema_enforcement_failed`, `refusal` and `max_tokens` — is a provider failure.

## Schema

```json
{
  "type": "object",
  "properties": {
    "titulo_curto": {
      "type": "string",
      "description": "Título para o Mercado Livre, em português do Brasil, orientado a busca: começa pelos termos que o comprador digitaria (o que é o produto, material, atributo que o distingue). Até 60 caracteres."
    },
    "titulo_longo": {
      "type": "string",
      "description": "Título para a Shopee, mesmas regras, até 120 caracteres."
    },
    "dimensoes": {
      "type": "object",
      "properties": {
        "comprimento_cm": { "type": ["number", "null"] },
        "largura_cm": { "type": ["number", "null"] },
        "altura_cm": { "type": ["number", "null"] },
        "origem": { "type": "string", "enum": ["prompt", "photo_estimate", "unknown"] }
      },
      "required": ["comprimento_cm", "largura_cm", "altura_cm", "origem"],
      "additionalProperties": false
    },
    "objecoes": {
      "type": "array",
      "description": "De 3 a 5 objeções. Menos de 3 ou mais de 5 faz a resposta ser recusada.",
      "items": {
        "type": "object",
        "properties": {
          "objecao": { "type": "string" },
          "resposta": { "type": "string" }
        },
        "required": ["objecao", "resposta"],
        "additionalProperties": false
      }
    }
  },
  "required": ["titulo_curto", "titulo_longo", "dimensoes", "objecoes"],
  "additionalProperties": false
}
```

## Why the field names are Portuguese here

The model is being asked to write Brazilian Portuguese, and a schema whose own field names are in
the same language measurably reduces the chance of an English answer leaking into a field. The
adapter maps these names onto the domain shapes, which use the contract's English `snake_case` names
(`length_cm`, `width_cm`, `height_cm`, `source`). **The mapping lives in the adapter and nowhere
else** — the wire never sees a Portuguese field name, and the domain never sees one either.

Mapping, exactly:

| Tool field | Domain field |
|---|---|
| `titulo_curto` | `DraftTitles.short` |
| `titulo_longo` | `DraftTitles.long` |
| `dimensoes.comprimento_cm` | `Dimensions.length_cm` |
| `dimensoes.largura_cm` | `Dimensions.width_cm` |
| `dimensoes.altura_cm` | `Dimensions.height_cm` |
| `dimensoes.origem` | `Dimensions.source` |
| `objecoes[].objecao` | `Objection.objection` |
| `objecoes[].resposta` | `Objection.answer` |

## Where the limits are really enforced

The 60/120 character limits and the 3–5 objection count appear in the schema as a request, not as a
guarantee:

- **Titles**: `strict: true` cannot enforce `maxLength` on generated prose reliably, and a model that
  overshoots by three characters has not failed. The service cuts the title at the last whole word
  inside the limit (`fit_title`). The schema's `description` states the limit so the model aims for
  it; the domain makes it true.
- **Objections**: the count is stated in the field's `description` and enforced by the use case,
  which retries once and then fails (FR-016). A schema is a request to a generator, not a validator
  of record.

  `minItems`/`maxItems` were declared in the first version of this document and had to be removed
  during implementation (2026-12-28): a strict tool carrying either rejects the whole request with
  `400 tools.0.custom: For 'array' type, 'minItems' values other than 0 or 1 are not supported`.
  Declaring the range here therefore bought nothing and made **every** call fail, so the range is
  asked for in words. Verified against the live API before and after the change; the range itself
  is unchanged and is still enforced, one layer up.

## The second call

The description call takes no tool and no schema. It receives the same photo blocks, the note, and
the titles from this call as context, and its text is streamed. Its only contract is "Brazilian
Portuguese, search-oriented prose, no field names" — the prompt file carries it.
