"""The Server-Sent Events encoder, checked against the contract's own example stream.

The wire format is four lines per event, which is why this service writes them itself instead of
taking a dependency on an SSE library (research.md §5). Four lines are easy to get subtly wrong --
a missing blank line, a pretty-printed payload, an escaped accent -- and each mistake breaks a
different half of the storefront's parser, so the encoder gets its own tests.

The expected bytes come from `contracts/product-content.md` §5, read from disk, so the encoder is
checked against the document the storefront was built from rather than against a copy of it.
"""

import base64
import json
import re
from pathlib import Path
from typing import Any

import pytest

from catalog_ai.api.schemas import image_event
from catalog_ai.api.sse import encode_event
from catalog_ai.domain.product_content import (
    PAYLOAD_BY_EVENT,
    DescriptionChunk,
    Dimensions,
    DimensionSource,
    Done,
    ErrorCode,
    EventName,
    EventPayload,
    Objection,
    Objections,
    ProductContentError,
    Titles,
)
from catalog_ai.domain.product_image import (
    OUTPUT_MEDIA_TYPE,
    GeneratedImage,
    ImageKind,
    ImageSummary,
)

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts" / "product-content.md"


def _successful_example_frames() -> list[tuple[EventName, dict[str, Any]]]:
    """The frames of the contract's §5 success stream, in order."""
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    # Contract 1.1 added two more streams that also end in `done` (images only, and a run with a
    # measurement image), so "ends in done" no longer identifies §5 on its own. The success
    # stream is the one carrying *all five* text results; the 1.1 examples each omit some.
    blocks = [
        block
        for block in re.findall(r"^```text\n(.*?)^```", text, flags=re.DOTALL | re.MULTILINE)
        if "event: done" in block
        and all(
            f"event: {name.value}" in block
            for name in (
                EventName.TITLES,
                EventName.DESCRIPTION,
                EventName.DIMENSIONS,
                EventName.OBJECTIONS,
            )
        )
        and "event: image" not in block
    ]
    assert len(blocks) == 1, (
        f"Expected exactly one complete text-only success stream in {CONTRACT_PATH.name}, "
        f"found {len(blocks)}."
    )

    frames: list[tuple[EventName, dict[str, Any]]] = []
    pending: str | None = None
    for raw in blocks[0].splitlines():
        line = raw.strip()
        if line.startswith("event:"):
            pending = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            assert pending is not None
            frames.append((EventName(pending), json.loads(line.removeprefix("data:").strip())))
            pending = None
    assert frames, "the success example yielded no frames"
    return frames


def _as_written(value: Any) -> Any:
    """Normalise 20.0 to 20, recursively.

    `Dimensions.length_cm` is a `float`, so a whole number round-trips as `20.0` where the
    contract writes `20`. On the wire the two are the same JSON number and the storefront
    cannot tell them apart, so this comparison treats them as equal rather than pretending
    the encoder can reproduce the document byte for byte.
    """
    if isinstance(value, dict):
        return {key: _as_written(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_as_written(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


TITLES = Titles(short="Suporte de Headset", long="Suporte de Headset Preto Fosco em 3D")


@pytest.fixture(scope="module")
def frames() -> list[tuple[EventName, dict[str, Any]]]:
    """The contract's §5 frames, read from disk once for the whole module."""
    return _successful_example_frames()


class TestTheFraming:
    """FR-002, FR-003: `event:`, `data:`, blank line. Nothing else."""

    def test_one_event_renders_as_the_contract_s_four_lines(self) -> None:
        assert encode_event(EventName.DESCRIPTION, DescriptionChunk(chunk="Suporte ")) == (
            'event: description\ndata: {"chunk":"Suporte "}\n\n'
        )

    def test_every_frame_ends_with_exactly_one_blank_line(self) -> None:
        """Two blank lines would be read as an extra, empty event; none would merge frames."""
        encoded = encode_event(EventName.TITLES, TITLES)

        assert encoded.endswith("\n\n")
        assert not encoded.endswith("\n\n\n")

    def test_the_payload_sits_on_a_single_line(self) -> None:
        """A newline inside `data:` would end the frame early, truncating the payload."""
        encoded = encode_event(EventName.TITLES, TITLES)

        body = encoded.removeprefix("event: titles\n").removesuffix("\n\n")

        assert body.startswith("data: ")
        assert "\n" not in body

    def test_the_event_name_is_the_contract_s_name(self) -> None:
        for name, payload in (
            (EventName.TITLES, TITLES),
            (EventName.DESCRIPTION, DescriptionChunk(chunk="x")),
            (EventName.DONE, Done()),
        ):
            assert encode_event(name, payload).startswith(f"event: {name.value}\n")

    def test_done_carries_an_empty_object(self) -> None:
        """DR-1: `done` carries nothing, but it still has to carry a valid JSON body."""
        assert encode_event(EventName.DONE, Done()) == "event: done\ndata: {}\n\n"


class TestThePayload:
    """The JSON half: compact, `snake_case`, and readable in Portuguese."""

    def test_the_json_is_compact(self) -> None:
        """Pretty-printed JSON would put newlines inside `data:` and break the frame."""
        encoded = encode_event(EventName.TITLES, TITLES)

        assert '", "' not in encoded
        assert '": ' not in encoded

    def test_field_names_are_snake_case(self) -> None:
        dimensions = Dimensions(
            length_cm=20, width_cm=15, height_cm=10, source=DimensionSource.PHOTO_ESTIMATE
        )

        encoded = encode_event(EventName.DIMENSIONS, dimensions)

        assert '"length_cm"' in encoded
        assert '"lengthCm"' not in encoded

    def test_portuguese_accents_survive_unescaped(self) -> None:
        """`\\u00e3` is valid JSON, but the contract's examples are written in plain UTF-8 and
        the panel shows whatever arrives."""
        encoded = encode_event(
            EventName.DESCRIPTION, DescriptionChunk(chunk="Impressão 3D, acabamento fosco")
        )

        assert "Impressão" in encoded
        assert "\\u" not in encoded

    def test_a_measurement_that_is_unknown_is_sent_as_null_not_omitted(self) -> None:
        """The storefront reads `source` and the three fields; a missing key is not the same as
        a null one for a typed parser."""
        encoded = encode_event(EventName.DIMENSIONS, Dimensions(source=DimensionSource.UNKNOWN))

        assert json.loads(encoded.splitlines()[1].removeprefix("data: ")) == {
            "length_cm": None,
            "width_cm": None,
            "height_cm": None,
            "source": "unknown",
        }

    def test_the_error_event_carries_its_status(self) -> None:
        """ER-2: once the stream is open the status line is long gone, so the body carries it."""
        error = ProductContentError(
            code=ErrorCode.PROVIDER_FAILED, message="A geração falhou.", status=502
        )

        payload = json.loads(encode_event(EventName.ERROR, error).splitlines()[1][len("data: ") :])

        assert payload == {
            "code": "provider_failed",
            "message": "A geração falhou.",
            "status": 502,
            "photo_index": None,
        }


class TestAgainstTheContractDocument:
    """Every frame of the contract's §5 example, re-encoded from its own payload."""

    def test_the_example_covers_every_result_event(
        self, frames: list[tuple[EventName, dict[str, Any]]]
    ) -> None:
        """Without this, a shrunken example would make the comparison below pass vacuously."""
        assert {name for name, _ in frames} == {
            EventName.TITLES,
            EventName.DESCRIPTION,
            EventName.DIMENSIONS,
            EventName.OBJECTIONS,
            EventName.DONE,
        }

    def test_each_frame_re_encodes_to_what_the_contract_shows(
        self, frames: list[tuple[EventName, dict[str, Any]]]
    ) -> None:
        for name, data in frames:
            payload: EventPayload = PAYLOAD_BY_EVENT[name].model_validate(data)

            lines = encode_event(name, payload).split("\n")

            assert lines[0] == f"event: {name.value}"
            assert lines[1].startswith("data: ")
            assert lines[2:] == ["", ""]
            assert _as_written(json.loads(lines[1].removeprefix("data: "))) == _as_written(data)

    def test_the_text_frames_match_the_document_character_for_character(
        self, frames: list[tuple[EventName, dict[str, Any]]]
    ) -> None:
        """The frames with no numbers in them are reproduced exactly, field order included.

        `dimensions` is excluded only because `20` round-trips as `20.0`; the test above
        covers it on the numbers' own terms.
        """
        compared = 0
        for name, data in frames:
            if name is EventName.DIMENSIONS:
                continue
            payload: EventPayload = PAYLOAD_BY_EVENT[name].model_validate(data)
            as_written = json.dumps(data, ensure_ascii=False, separators=(",", ":"))

            assert encode_event(name, payload) == f"event: {name.value}\ndata: {as_written}\n\n"
            compared += 1

        assert compared >= 4, f"Expected at least four number-free frames, compared {compared}."


class TestTheWholeStreamJoinsUp:
    """A run's frames, concatenated, are what a client actually reads."""

    def test_a_whole_run_parses_back_into_its_events(self) -> None:
        events: list[tuple[EventName, EventPayload]] = [
            (EventName.TITLES, TITLES),
            (EventName.DESCRIPTION, DescriptionChunk(chunk="Suporte de headset ")),
            (EventName.DESCRIPTION, DescriptionChunk(chunk="impresso em 3D.")),
            (EventName.DIMENSIONS, Dimensions(source=DimensionSource.UNKNOWN)),
            (
                EventName.OBJECTIONS,
                Objections(
                    items=[
                        Objection(objection=f"Dúvida {i}?", answer=f"Resposta {i}.")
                        for i in range(3)
                    ]
                ),
            ),
            (EventName.DONE, Done()),
        ]

        stream = "".join(encode_event(name, payload) for name, payload in events)

        assert [
            line.removeprefix("event: ") for line in stream.splitlines() if line.startswith("event")
        ] == ["titles", "description", "description", "dimensions", "objections", "done"]
        assert stream.count("\n\n") == len(events)


class TestImageEvents:
    """EDI-160: an image is a result like any other, carried in one frame.

    The risk this guards is specific: an image payload is thousands of times larger than a title
    and arrives base64-encoded. If any of it were to break across lines, SSE's own framing would
    read the remainder as a separate event and the receiver would see a truncated picture.
    """

    def test_an_image_renders_as_one_frame_with_its_data_on_a_single_line(self) -> None:
        image = GeneratedImage(
            kind=ImageKind.SCENE,
            position=2,
            media_type=OUTPUT_MEDIA_TYPE,
            data=bytes(range(256)) * 40,
        )

        frame = encode_event(EventName.IMAGE, image_event(image))

        head, data_line, blank, tail = frame.split("\n")
        assert head == "event: image"
        assert data_line.startswith("data: ")
        assert (blank, tail) == ("", "")
        # One `data:` line and nothing else: base64 contains no newline, which is exactly why
        # it is used rather than any raw encoding.
        assert frame.count("data:") == 1

    def test_the_image_survives_the_round_trip_byte_for_byte(self) -> None:
        """A photograph that decodes to something other than what was generated is worse than
        no photograph: it would reach a listing looking subtly corrupt."""
        original = bytes(range(256)) * 97

        frame = encode_event(
            EventName.IMAGE,
            image_event(
                GeneratedImage(
                    kind=ImageKind.MEASUREMENT,
                    position=0,
                    media_type=OUTPUT_MEDIA_TYPE,
                    data=original,
                )
            ),
        )
        payload = json.loads(frame.split("data: ", 1)[1].strip())

        assert base64.b64decode(payload["data_base64"]) == original
        assert payload["kind"] == "measurement"
        assert payload["position"] == 0
        assert payload["media_type"] == "image/jpeg"

    def test_the_summary_renders_with_the_contracts_field_names(self) -> None:
        frame = encode_event(
            EventName.IMAGE_SUMMARY,
            ImageSummary(requested=3, delivered=2, measurement_included=False),
        )
        payload = json.loads(frame.split("data: ", 1)[1].strip())

        assert payload == {"requested": 3, "delivered": 2, "measurement_included": False}
