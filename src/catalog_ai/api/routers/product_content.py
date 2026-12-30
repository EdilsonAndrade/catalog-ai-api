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

from fastapi import APIRouter, File, Form, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse

from catalog_ai.api.dependencies import (
    ProductContentLlmDep,
    ProductImageLlmDep,
    SettingsDep,
)
from catalog_ai.api.sse import encode_event
from catalog_ai.application.errors import ProviderFailure
from catalog_ai.application.use_cases.generate_product_content import (
    ProductContentEvent,
    generate_product_content,
)
from catalog_ai.application.use_cases.generate_product_images import generate_product_images
from catalog_ai.domain.product_content import (
    STATUS_BY_ERROR_CODE,
    EventName,
    ProductContentError,
    RequestRejected,
    validate_photos,
)
from catalog_ai.domain.product_image import (
    GeneratedImage,
    ImageRequest,
    MeasurementOverlay,
    resolve_parts,
    resolve_scene_count,
)
from catalog_ai.infrastructure.image_pipeline import draw_measurement_overlay, normalise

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
    image_llm: ProductImageLlmDep,
    settings: SettingsDep,
    photos: Annotated[list[UploadFile] | None, File()] = None,
    note: Annotated[str | None, Form()] = None,
    generate_images: Annotated[bool | None, Form()] = None,
    generate_text: Annotated[bool | None, Form()] = None,
    generate_objections: Annotated[bool | None, Form()] = None,
    image_count: Annotated[int | None, Form()] = None,
) -> Response:
    """Stream the results for one to five photos, an optional note and the three switches.

    `photos` defaults to None rather than being required by the framework: zero parts is
    `no_photo` in the contract's own words, which the domain says and FastAPI's 422 would not.

    `note` is collapsed to `""` when absent, empty or blank -- the contract makes absent and
    empty equivalent, so the provider must not be able to tell them apart.

    Each switch defaults to `None`, meaning absent, which `resolve_parts` reads as "yes". That
    is what keeps a request sending no switches identical to a contract 1.0 request.

    `image_count` is likewise `None` when absent, which `resolve_scene_count` reads as the
    default of three. Typed `int | None` rather than `int` so a value outside the range is
    refused by the domain with the contract's own code and message, instead of by the framework
    with a 422 the contract never mentions.

    Returns `Response` rather than `StreamingResponse` because a refused request is an ordinary
    JSON body: the whole point of pulling the first event here is that the status line is still
    open to negotiation at this stage.
    """
    try:
        # Decided before the uploads are read: a run that can produce nothing should not cost
        # the seller the time of sending their photos anywhere, let alone a provider call.
        parts = resolve_parts(generate_images, generate_text, generate_objections)
        # Resolved here, before the uploads are read, so a mistyped count costs the seller
        # nothing -- not even the time of sending their photos. Zero when images were not
        # asked for, which is also what `image_summary` would report.
        scene_count = resolve_scene_count(image_count) if parts.images else 0
    except RequestRejected as rejected:
        return _refusal(rejected.error)

    uploaded = [((photo.content_type or ""), await photo.read()) for photo in photos or []]

    try:
        # Judged from the bytes, never from the declared type.
        validated = validate_photos(uploaded)
    except RequestRejected as rejected:
        # No provider call has been made, and none will be: a bad request costs nothing.
        return _refusal(rejected.error)

    cleaned_note = (note or "").strip()

    # `images` is the single runtime signal that images were asked for: the use case produces
    # image events when, and only when, it is not None. `parts.images` is the decision; this
    # generator is that decision made concrete, so the two cannot drift apart.
    images = None
    if parts.images:
        # A factory, not a generator: the measurement figures are only known once the facts
        # call has returned, which happens inside the use case. This supplies the how; the use
        # case calls it with the size it established, or with `None` when it established none.
        def images(overlay: MeasurementOverlay | None) -> AsyncIterator[GeneratedImage]:
            return generate_product_images(
                image_llm,
                validated,
                ImageRequest(
                    scene_count=scene_count,
                    scene_instruction=cleaned_note,
                    overlay=overlay,
                ),
                normalise=normalise,
                draw_overlay=draw_measurement_overlay,
                concurrency=settings.image_concurrency,
            )

    events = generate_product_content(
        llm,
        validated,
        cleaned_note,
        parts=parts,
        images=images,
        image_count=scene_count,
    )

    try:
        # The one pull that decides the status line. A failure here is still negotiable; the
        # same failure one event later is not, and has to travel as an `error` event instead.
        first = await anext(events)
    except ProviderFailure as failure:
        return _refusal(_failure_error(failure))

    return StreamingResponse(
        _frames(first, events),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )


def _refusal(error: ProductContentError) -> JSONResponse:
    """The contract's refusal body, with the status its own table fixes.

    `status` is excluded rather than sent as null: before the stream opens the status line
    carries it, and the contract's § 6 examples show the field absent. It reappears inside an
    `error` event, where there is no status line to read it from.
    """
    return JSONResponse(
        status_code=STATUS_BY_ERROR_CODE[error.code],
        content=error.model_dump(mode="json", exclude={"status"}),
    )


def _failure_error(failure: ProviderFailure, *, with_status: bool = False) -> ProductContentError:
    """The seller's half of a provider failure, shaped for whichever path carries it.

    `failure.reason` -- the provider's own words, which may carry a URL, a request id or the
    text of a credential -- is deliberately not read here. It belongs to the log, and the use
    case has already written it there (FR-022).
    """
    status = STATUS_BY_ERROR_CODE[failure.code]
    return ProductContentError(
        code=failure.code,
        message=failure.message,
        status=status if with_status else None,
    )


async def _frames(
    first: ProductContentEvent, rest: AsyncIterator[ProductContentEvent]
) -> AsyncIterator[str]:
    """Re-emit the event that was pulled to decide the status, then drain the others.

    A failure from here on cannot change the status line -- it was sent with the first event --
    so it travels as an `error` event carrying the status it would have been. Nothing follows
    it: the generator has already stopped, so no `done` can be sent, and the receiver is told
    to discard the partial result rather than left to guess from a stream that merely ends.
    """
    yield encode_event(*first)
    try:
        async for event in rest:
            yield encode_event(*event)
    except ProviderFailure as failure:
        yield encode_event(EventName.ERROR, _failure_error(failure, with_status=True))
