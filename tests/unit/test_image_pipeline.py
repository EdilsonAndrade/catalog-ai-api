"""Unit tests: the normalisation that turns provider output into the contract's promises.

The contract promises every delivered image is square, about 1200x1200, JPEG and at most 1 MB.
None of those can be obtained by asking a provider politely -- research.md §1 records the aspect
ratio being ignored outright on one model -- so they are measured here, on real bytes, with a real
image library. Nothing in this file is mocked: the pipeline either produces a conforming JPEG or
the test fails.
"""

from io import BytesIO

import pytest
from PIL import Image

from catalog_ai.application.errors import ImageProviderFailure
from catalog_ai.domain.product_image import (
    JPEG_QUALITY_LADDER,
    MAX_IMAGE_BYTES,
    OUTPUT_EDGE_PX,
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    ImageKind,
    fits_byte_ceiling,
)
from catalog_ai.infrastructure.image_pipeline import normalise


def _png(width: int, height: int, *, mode: str = "RGB", colour: object = (10, 120, 200)) -> bytes:
    buffer = BytesIO()
    Image.new(mode, (width, height), colour).save(buffer, format="PNG")  # type: ignore[arg-type]
    return buffer.getvalue()


def _noisy_jpeg(edge: int) -> bytes:
    """An image that does not compress well, for exercising the quality ladder.

    Per-pixel pseudo-random noise: JPEG's whole strategy is discarding high-frequency detail, so
    noise is the worst case and the one that actually pushes a 1200x1200 encode over 1 MB.
    """
    image = Image.new("RGB", (edge, edge))
    state = 12345
    pixels = []
    for _ in range(edge * edge):
        state = (state * 1103515245 + 12345) % (2**31)
        pixels.append((state % 256, (state >> 8) % 256, (state >> 16) % 256))
    image.putdata(pixels)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _opened(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image


# --------------------------------------------------------------------------------------
# The shape and format promises (FR-016).
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (1024, 1024),  # already square, the ordinary case
        (1920, 1080),  # landscape: the provider ignored the aspect ratio
        (1080, 1920),  # portrait
        (400, 300),  # smaller than the output, so it is scaled up
        (3000, 3000),  # larger than the output, so it is scaled down
        (1201, 1200),  # one pixel off square
    ],
)
def test_any_input_shape_becomes_the_agreed_square(width: int, height: int) -> None:
    """Whatever the provider returns, the storefront receives 1200x1200.

    The storefront's own upload path warns below 1200x1200, so landing exactly on it is what
    keeps applied images free of a resolution warning.
    """
    result = normalise(_png(width, height))

    assert result is not None
    image = _opened(result)
    assert image.size == (OUTPUT_EDGE_PX, OUTPUT_EDGE_PX)
    assert image.format == "JPEG"


def test_a_wide_image_is_cropped_from_the_centre() -> None:
    """The prompt asks for a centred product with a margin, so the crop takes the middle.

    Checked by colouring the centre differently from the edges: a centre crop keeps the centre
    colour, a left- or top-anchored crop would not.
    """
    image = Image.new("RGB", (900, 300), (255, 0, 0))
    image.paste(Image.new("RGB", (300, 300), (0, 0, 255)), (300, 0))  # blue middle third
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    result = normalise(buffer.getvalue())

    assert result is not None
    centre = _opened(result).getpixel((OUTPUT_EDGE_PX // 2, OUTPUT_EDGE_PX // 2))
    assert isinstance(centre, tuple)
    red, green, blue = centre[0], centre[1], centre[2]
    assert blue > 200 and red < 60, f"expected the blue centre third, got {centre}"
    assert green < 60


def test_transparency_is_flattened_onto_white_not_black() -> None:
    """JPEG has no alpha channel. Without compositing, a transparent background turns black —
    which would be a very visible defect on a product photograph for a white storefront."""
    result = normalise(_png(800, 800, mode="RGBA", colour=(0, 0, 0, 0)))

    assert result is not None
    corner = _opened(result).getpixel((5, 5))
    assert isinstance(corner, tuple)
    assert all(channel > 240 for channel in corner[:3]), f"expected white, got {corner}"


# --------------------------------------------------------------------------------------
# The byte ceiling (FR-016, SC-003) -- a hard limit, measured after encoding.
# --------------------------------------------------------------------------------------


def test_an_ordinary_image_fits_well_inside_the_ceiling() -> None:
    result = normalise(_png(2000, 2000))

    assert result is not None
    assert fits_byte_ceiling(result)


def test_a_badly_compressing_image_is_still_brought_under_the_ceiling() -> None:
    """The reason the quality ladder exists: full-frame noise at 1200x1200 exceeds 1 MB at
    quality 90, so the encoder has to step down until it fits rather than deliver it oversized."""
    result = normalise(_noisy_jpeg(1400))

    assert result is not None
    assert len(result) <= MAX_IMAGE_BYTES


def test_the_result_always_satisfies_the_domain_model() -> None:
    """The pipeline's output is fed straight into `GeneratedImage`, which refuses anything over
    the ceiling. This is the join between the two halves of the promise."""
    result = normalise(_png(1500, 900))

    assert result is not None
    image = GeneratedImage(
        kind=ImageKind.SCENE, position=0, media_type=OUTPUT_MEDIA_TYPE, data=result
    )
    assert image.data == result


def test_the_quality_ladder_descends_and_stops_at_a_usable_quality() -> None:
    """Below 75 the image would be visibly degraded, so the pipeline declines instead."""
    assert list(JPEG_QUALITY_LADDER) == sorted(JPEG_QUALITY_LADDER, reverse=True)
    assert JPEG_QUALITY_LADDER[-1] >= 75


def test_an_image_that_cannot_fit_is_declined_rather_than_delivered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Returning None is "one image did not arrive", which `image_summary` then states.

    Forced by shrinking the ceiling rather than by constructing a pathological image, because
    what is being tested is the decision, not the encoder's compression ratio.
    """
    monkeypatch.setattr(
        "catalog_ai.infrastructure.image_pipeline.fits_byte_ceiling", lambda _: False
    )

    assert normalise(_png(800, 800)) is None


# --------------------------------------------------------------------------------------
# Bad provider output.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"this is not an image at all",
        b"\xff\xd8\xff" + b"\x00" * 50,  # a JPEG magic number and then rubbish
    ],
)
def test_undecodable_bytes_are_reported_as_a_provider_failure(payload: bytes) -> None:
    """A provider that answers with something that is not a picture has failed, and the error
    has to say so -- not surface later as a confusing crash inside a resize."""
    with pytest.raises(ImageProviderFailure) as caught:
        normalise(payload)

    # The engineer's half names the size; the seller's half never mentions bytes at all.
    assert "not a decodable image" in caught.value.reason
    assert "imagens" in caught.value.message.lower()
