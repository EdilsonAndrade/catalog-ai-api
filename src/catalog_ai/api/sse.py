"""The Server-Sent Events wire format, in the one place that knows about it.

Four lines per event is the whole format `contracts/product-content.md` asks for, so this is
hand-written rather than taken from a library (research.md §5, Principle IV). It lives in the API
layer because SSE is a delivery concern: the use case yields `(name, payload)` pairs and never
formats anything.
"""

from catalog_ai.domain.product_content import EventName, EventPayload


def encode_event(name: EventName, payload: EventPayload) -> str:
    """Render one event as the contract's `event:` / `data:` / blank-line frame.

    The payload is serialised by Pydantic, which gives compact JSON with the model's own
    `snake_case` field names and raw UTF-8 -- so an accent arrives as the character the panel
    shows, not as an escape. Nothing is omitted: a measurement that is unknown is sent as
    `null`, because a missing key and a null one are different things to a typed parser.

    Returned as `str` rather than `bytes`; `StreamingResponse` encodes it as UTF-8, which the
    `text/event-stream` media type already declares.
    """
    return f"event: {name.value}\ndata: {payload.model_dump_json()}\n\n"
