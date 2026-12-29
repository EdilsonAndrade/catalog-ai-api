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

from PIL import Image, UnidentifiedImageError

from catalog_ai.application.errors import ImageProviderFailure
from catalog_ai.domain.product_image import (
    JPEG_QUALITY_LADDER,
    OUTPUT_EDGE_PX,
    fits_byte_ceiling,
)

logger = logging.getLogger(__name__)

_WHITE = (255, 255, 255)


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
    with _decoded(data) as source:
        squared = _centre_square(source)
        resized = squared.resize((OUTPUT_EDGE_PX, OUTPUT_EDGE_PX), Image.Resampling.LANCZOS)
        return _encode_within_the_ceiling(resized)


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
