"""`POST /v1/product-content`: the endpoint `contracts/product-content.md` describes.

The whole design of this module is in one sentence: the **first** event is pulled from the use
case before the response is returned, so the status line is only committed once there is
something to stream.

That is what makes the contract's two failure paths implementable at all. `StreamingResponse`
sends its status as soon as it is returned, so everything judged before the titles exist can
still be an ordinary JSON response, and everything after has to be an `error` event. Pull one,
then stream the rest.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import StreamingResponse

from catalog_ai.api.dependencies import ProductContentLlmDep
from catalog_ai.api.sse import encode_event
from catalog_ai.application.use_cases.generate_product_content import (
    ProductContentEvent,
    generate_product_content,
)
from catalog_ai.domain.product_content import validate_photos

router = APIRouter(prefix="/v1", tags=["product-content"])

STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    # Without this, a proxy in front of the service buffers the stream into one lump and
    # defeats the whole point of sending the description in pieces.
    "X-Accel-Buffering": "no",
}


@router.post(
    "/product-content",
    response_class=StreamingResponse,
    summary="Generate draft product content from photos and an optional note",
)
async def create_product_content(
    llm: ProductContentLlmDep,
    photos: Annotated[list[UploadFile] | None, File()] = None,
    note: Annotated[str | None, Form()] = None,
) -> StreamingResponse:
    """Stream the five results for one to five photos and an optional note.

    `photos` defaults to None rather than being required by the framework: zero parts is
    `no_photo` in the contract's own words, which the domain says and FastAPI's 422 would not.

    `note` is collapsed to `""` when absent, empty or blank -- the contract makes absent and
    empty equivalent, so the provider must not be able to tell them apart.
    """
    parts = [((photo.content_type or ""), await photo.read()) for photo in photos or []]

    # Judged from the bytes, never from the declared type. Raises `RequestRejected`.
    validated = validate_photos(parts)

    events = generate_product_content(llm, validated, (note or "").strip())
    first = await anext(events)

    return StreamingResponse(
        _frames(first, events),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )


async def _frames(
    first: ProductContentEvent, rest: AsyncIterator[ProductContentEvent]
) -> AsyncIterator[str]:
    """Re-emit the event that was pulled to decide the status, then drain the others."""
    yield encode_event(*first)
    async for event in rest:
        yield encode_event(*event)
