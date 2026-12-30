"""Turning whatever the provider returned into what the contract promised.

The only module that imports Pillow; the guard in tests/unit/test_architecture.py keeps it that
way, so the image library can be replaced by editing one file.

The contract promises three things about every delivered image -- square, about 1200x1200, JPEG,
and **at most 1 MB** -- and a provider cannot be relied on for any of them. Even the aspect ratio
is only a request: research.md §1 records a report of `ImageConfig(aspect_ratio=...)` being
ignored outright on a newer model. So nothing here trusts the provider's output; it measures it.

The byte ceiling in particular has to be measured *after* encoding, because how large a JPEG
comes out depends on what is in the picture: a busy generated scene at quality 90 can exceed 1 MB
where a plain studio shot does not. Hence the quality ladder rather than one fixed quality.
"""

import logging
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from catalog_ai.application.errors import ImageProviderFailure
from catalog_ai.domain.product_image import (
    JPEG_QUALITY_LADDER,
    OUTPUT_EDGE_PX,
    MeasurementOverlay,
    fits_byte_ceiling,
)

logger = logging.getLogger(__name__)

_WHITE = (255, 255, 255)

# The overlay's geometry, fixed rather than measured. research.md §4: the generation prompt asks
# for the product centred with a clear margin on a plain background, so the lines can sit at
# known insets without detecting the product's outline -- which, got wrong, would draw a line
# across the very thing the image exists to show.
_INSET = 64
_LINE_WIDTH = 4
_TICK = 18
_DEPTH_RUN = 130
_LABEL_GAP = 16
_FONT_SIZE = 44
_STROKE = 3
_INK = (24, 24, 24)


def normalise(data: bytes) -> bytes | None:
    """Square, resize and JPEG-encode provider bytes, or return None if it cannot fit.

    Returns `None` rather than raising when even the lowest quality in the ladder stays over the
    ceiling: that is not a failure of the provider, it is an image this service will not deliver
    (FR-016). The caller counts it as one image that did not arrive, which `image_summary` then
    states. Shipping it visibly degraded below quality 75, or shipping it oversized, are both
    worse answers.

    Raises:
        ImageProviderFailure: the bytes are not a decodable image at all. That *is* a provider
            failure -- it answered with something that is not a picture.
    """
    with _prepared(data) as image:
        return _encode_within_the_ceiling(image)


def draw_measurement_overlay(data: bytes, overlay: MeasurementOverlay) -> bytes | None:
    """The measurement image: the clean photograph with its dimension figures drawn on.

    The second half of research.md §4's two-step design. The model produced the photograph; the
    figures are drawn here, in code, from the measurements the run already established. That is
    what makes FR-041 absolute rather than hopeful: an image model asked to write "20 cm" can
    write "2O cm", and a wrong measurement on a listing is the invented size this whole feature
    exists to prevent.

    Only the dimensions in `overlay` are drawn. A `None` label leaves that line out entirely
    rather than drawing a line with no figure, so a product known only by its height gets one
    line (FR-021, FR-041).

    Deterministic: the same photograph and the same measurements produce the same bytes, which
    is what lets a test assert the result without a model.

    Returns `None` on the same condition as `normalise`, and raises the same failure.
    """
    with _prepared(data) as image:
        _draw_dimension_lines(image, overlay)
        return _encode_within_the_ceiling(image)


def _prepared(data: bytes) -> Image.Image:
    """Provider bytes as a square `OUTPUT_EDGE_PX` RGB image, ready to draw on or encode.

    Shared by both entry points so the measurement image and a scene image are the same shape
    and go through the same checks -- the overlay is the only difference between them.
    """
    with _decoded(data) as source:
        squared = _centre_square(source)
        return squared.resize((OUTPUT_EDGE_PX, OUTPUT_EDGE_PX), Image.Resampling.LANCZOS)


def _draw_dimension_lines(image: Image.Image, overlay: MeasurementOverlay) -> None:
    """Draw a line and its figure for each established dimension, in place.

    Width runs along the bottom, height up the left side, and depth as a short diagonal from
    the corner where they meet -- the arrangement a buyer already recognises from marketplace
    listings. Every figure is drawn with a white outline so it stays legible over a dark scene
    as well as a light one.
    """
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=_FONT_SIZE)
    far = OUTPUT_EDGE_PX - _INSET

    if overlay.width_label is not None:
        draw.line([(_INSET, far), (far, far)], fill=_INK, width=_LINE_WIDTH)
        _ticks(draw, [(_INSET, far), (far, far)], vertical=True)
        _figure(draw, overlay.width_label, (OUTPUT_EDGE_PX // 2, far - _LABEL_GAP), "ms", font)

    if overlay.height_label is not None:
        draw.line([(_INSET, _INSET), (_INSET, far)], fill=_INK, width=_LINE_WIDTH)
        _ticks(draw, [(_INSET, _INSET), (_INSET, far)], vertical=False)
        _figure(
            draw,
            overlay.height_label,
            (_INSET + _LABEL_GAP, OUTPUT_EDGE_PX // 2),
            "lm",
            font,
        )

    if overlay.depth_label is not None:
        # Into the scene from the corner the other two share, which is how depth is shown when
        # a photograph has no third axis to run along.
        end = far - _DEPTH_RUN
        draw.line([(far, far), (end, end)], fill=_INK, width=_LINE_WIDTH)
        # Beyond the far end of the diagonal rather than beside its middle: a label placed at
        # the midpoint is crossed by the line it belongs to, which looked like a strikethrough.
        _figure(draw, overlay.depth_label, (end - _LABEL_GAP, end - _LABEL_GAP), "rs", font)


def _ticks(draw: ImageDraw.ImageDraw, ends: list[tuple[int, int]], *, vertical: bool) -> None:
    """The short end caps that make a line read as a measurement rather than a border."""
    for x, y in ends:
        if vertical:
            draw.line([(x, y - _TICK), (x, y + _TICK)], fill=_INK, width=_LINE_WIDTH)
        else:
            draw.line([(x - _TICK, y), (x + _TICK, y)], fill=_INK, width=_LINE_WIDTH)


def _figure(
    draw: ImageDraw.ImageDraw,
    text: str,
    at: tuple[int, int],
    anchor: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    """One figure, outlined in white so it survives whatever the model put behind it."""
    draw.text(
        at, text, font=font, fill=_INK, anchor=anchor, stroke_width=_STROKE, stroke_fill=_WHITE
    )


def _decoded(data: bytes) -> Image.Image:
    """Open provider bytes as an image, or fail as the provider's fault.

    `Image.open` is lazy, so the decode is forced with `load()` here: a truncated or corrupt
    payload would otherwise raise much later, inside the resize, where the traceback no longer
    says "the provider sent something that is not an image".
    """
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageProviderFailure(
            f"the image provider returned {len(data)} bytes that are not a decodable image"
        ) from exc
    return image


def _centre_square(image: Image.Image) -> Image.Image:
    """Crop to the largest centred square, flattening transparency onto white first.

    Centre-based, matching what the prompt asks the model for: the product centred with a clear
    margin. A smarter crop would have to find the product, and getting that wrong would cut the
    very thing the image exists to show -- so the instruction does the work and the crop stays
    predictable and testable.

    Transparency is composited onto white because JPEG has no alpha channel. Without this, a PNG
    with a transparent background would convert with a black one.
    """
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, _WHITE)
        flattened.paste(rgba, mask=rgba.split()[-1])
        image = flattened
    elif image.mode != "RGB":
        image = image.convert("RGB")

    width, height = image.size
    if width == height:
        return image

    edge = min(width, height)
    left = (width - edge) // 2
    top = (height - edge) // 2
    logger.info(
        "squaring a %dx%d image to %dx%d by centre crop",
        width,
        height,
        edge,
        edge,
    )
    return image.crop((left, top, left + edge, top + edge))


def _encode_within_the_ceiling(image: Image.Image) -> bytes | None:
    """Encode as JPEG, stepping the quality down until the bytes fit, or give up.

    `optimize=True` buys a few percent for free, and `progressive` is deliberately *not* set:
    some marketplace uploaders still handle baseline JPEG better, and the saving is small.
    """
    for quality in JPEG_QUALITY_LADDER:
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=quality, optimize=True)
        data = buffer.getvalue()
        if fits_byte_ceiling(data):
            if quality != JPEG_QUALITY_LADDER[0]:
                logger.info("image needed quality %d to fit the ceiling", quality)
            return data

    logger.warning(
        "an image could not be brought under the byte ceiling at quality %d; not delivering it",
        JPEG_QUALITY_LADDER[-1],
    )
    return None
