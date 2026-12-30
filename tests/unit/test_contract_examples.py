"""The contract document's own examples, parsed and validated against the domain models.

This is what makes `contracts/product-content.md` executable rather than prose (SC-008). The
storefront builds its panel against that document; if an example there drifts from the shapes in
`catalog_ai.domain.product_content`, the two halves of the feature disagree and nobody finds out
until the real endpoint is wired up. These tests make that drift fail the build instead.

The document is read from disk on purpose. Copying the examples into this file would defeat the
point: the thing under test is the document a developer actually reads.
"""

import base64
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from catalog_ai.domain.product_content import (
    PAYLOAD_BY_EVENT,
    RESULT_EVENT_ORDER,
    STATUS_BY_ERROR_CODE,
    Dimensions,
    DimensionSource,
    ErrorCode,
    EventName,
    ProductContentError,
    Titles,
)
from catalog_ai.domain.product_image import PAYLOAD_BY_EVENT_WITH_IMAGES, ImageSummary

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts" / "product-content.md"

Frame = tuple[EventName, dict[str, object]]


def _contract_text() -> str:
    assert CONTRACT_PATH.is_file(), (
        f"The contract is missing at {CONTRACT_PATH}. FR-001 requires it to exist at "
        "contracts/product-content.md in this repository."
    )
    return CONTRACT_PATH.read_text(encoding="utf-8")


def _fenced_blocks(text: str, language: str) -> list[str]:
    """Every fenced block of one language, in document order."""
    return re.findall(rf"^```{language}\n(.*?)^```", text, flags=re.DOTALL | re.MULTILINE)


def _event_stream_blocks() -> list[str]:
    """The fenced blocks that hold an event stream, i.e. contain at least one `event:` line."""
    return [b for b in _fenced_blocks(_contract_text(), "text") if "event:" in b]


def _parse_frames(block: str) -> list[Frame]:
    """Turn one example stream into its frames.

    Deliberately strict: a frame must be an `event:` line followed by a `data:` line, which is
    exactly what the contract's examples show. A loose parser here would let a malformed example
    through, which is the opposite of this file's job.
    """
    frames: list[Frame] = []
    pending_event: str | None = None

    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("event:"):
            assert pending_event is None, f"event '{pending_event}' had no data line"
            pending_event = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            assert pending_event is not None, "a data line arrived before any event line"
            payload = json.loads(line.removeprefix("data:").strip())
            frames.append((EventName(pending_event), payload))
            pending_event = None
        else:  # a comment the contract added inside the block, e.g. "<connection closes>"
            continue

    assert pending_event is None, f"event '{pending_event}' had no data line"
    return frames


def _validate(frames: list[Frame]) -> None:
    """Every frame's data must satisfy the model that owns that event."""
    for name, payload in frames:
        PAYLOAD_BY_EVENT[name].model_validate(payload)


class TestTheExamplesExistAtAll:
    """T020: the extraction must be honest.

    Without this, renaming a section or mangling a fence would make every other test in this file
    pass vacuously over an empty list, and the suite would go green while the contract rotted.
    """

    def test_the_contract_file_exists(self) -> None:
        assert CONTRACT_PATH.is_file()

    def test_at_least_three_example_streams_were_found(self) -> None:
        blocks = _event_stream_blocks()

        assert len(blocks) >= 3, (
            f"Expected at least three example event streams in {CONTRACT_PATH.name} "
            f"(success, failure after partial output, unknown dimensions), found {len(blocks)}. "
            "Either an example was removed or the fenced blocks no longer say ```text."
        )

    def test_every_example_stream_parses_into_frames(self) -> None:
        for block in _event_stream_blocks():
            assert _parse_frames(block), f"an example stream yielded no frames:\n{block}"

    def test_the_example_request_is_present(self) -> None:
        """FR-006 also requires a worked request, which is an ```http block, not a stream."""
        http_blocks = _fenced_blocks(_contract_text(), "http")

        assert any("POST /v1/product-content" in b for b in http_blocks), (
            "FR-006 requires one example request; no ```http block posts to /v1/product-content."
        )


class TestSuccessfulStream:
    """The contract's section 5 — the complete, successful run."""

    @pytest.fixture
    def frames(self) -> list[Frame]:
        for block in _event_stream_blocks():
            names = [name for name, _ in _parse_frames(block)]
            if EventName.DONE in names:
                return _parse_frames(block)
        pytest.fail("No example stream ends with a `done` event (contract section 5).")

    def test_every_payload_validates_against_its_model(self, frames: list[Frame]) -> None:
        _validate(frames)

    def test_the_events_arrive_in_the_order_the_contract_fixes(self, frames: list[Frame]) -> None:
        """FR-003: titles, description (one or more), dimensions, objections, done."""
        seen = [name for name, _ in frames]
        collapsed: list[EventName] = []
        for name in seen:
            if not collapsed or collapsed[-1] != name:
                collapsed.append(name)

        assert tuple(collapsed) == RESULT_EVENT_ORDER, (
            f"The example stream's event order is {collapsed}, but the contract fixes "
            f"{list(RESULT_EVENT_ORDER)}."
        )

    def test_the_run_ends_with_done(self, frames: list[Frame]) -> None:
        """DR/SR-1: `done` is the only signal that a run finished."""
        assert frames[-1][0] is EventName.DONE

    def test_the_description_arrives_in_more_than_one_piece(self, frames: list[Frame]) -> None:
        """The panel has to join chunks (FR-019). A single-chunk example would let a panel that
        simply overwrites the description pass its tests and then fail in production."""
        chunks = [p for name, p in frames if name is EventName.DESCRIPTION]

        assert len(chunks) >= 2, (
            "The success example sends the description in one piece, so it never exercises the "
            "joining the contract requires."
        )

    def test_the_titles_sit_inside_their_marketplace_limits(self, frames: list[Frame]) -> None:
        payload = next(p for name, p in frames if name is EventName.TITLES)

        titles = Titles.model_validate(payload)

        assert len(titles.short) <= 60
        assert len(titles.long) <= 120

    def test_the_objections_sit_inside_their_range(self, frames: list[Frame]) -> None:
        payload = next(p for name, p in frames if name is EventName.OBJECTIONS)

        assert 3 <= len(payload["items"]) <= 5  # type: ignore[arg-type]


class TestFailureAfterPartialOutput:
    """The contract's section 7 — a provider failure once the stream is already open."""

    @pytest.fixture
    def frames(self) -> list[Frame]:
        for block in _event_stream_blocks():
            names = [name for name, _ in _parse_frames(block)]
            if EventName.ERROR in names:
                return _parse_frames(block)
        pytest.fail("No example stream carries an `error` event (contract section 7).")

    def test_every_payload_validates_against_its_model(self, frames: list[Frame]) -> None:
        _validate(frames)

    def test_the_failure_arrives_after_output_has_already_started(
        self, frames: list[Frame]
    ) -> None:
        """ER-2: the whole reason this delivery path exists. An example that failed before any
        result would be indistinguishable from the pre-stream path."""
        names = [name for name, _ in frames]

        assert names.index(EventName.ERROR) > 0, (
            "The example fails before any result arrives, so it does not demonstrate the "
            "mid-stream failure path the contract describes."
        )
        assert EventName.TITLES in names

    def test_the_error_terminates_the_run(self, frames: list[Frame]) -> None:
        """ER-1: no `done` follows an error, and nothing arrives after it."""
        names = [name for name, _ in frames]

        assert names[-1] is EventName.ERROR
        assert EventName.DONE not in names

    def test_the_error_carries_the_status_and_code_the_contract_states(
        self, frames: list[Frame]
    ) -> None:
        payload = next(p for name, p in frames if name is EventName.ERROR)

        error = ProductContentError.model_validate(payload)

        assert error.code is ErrorCode.PROVIDER_FAILED
        assert error.status == STATUS_BY_ERROR_CODE[ErrorCode.PROVIDER_FAILED] == 502
        assert error.message


class TestUnknownDimensionsExample:
    """The contract's section 8 — the size that could not be established."""

    @pytest.fixture
    def payload(self) -> dict[str, object]:
        for block in _event_stream_blocks():
            for name, data in _parse_frames(block):
                if name is EventName.DIMENSIONS and data.get("source") == "unknown":
                    return data
        pytest.fail("No example shows dimensions with source 'unknown' (contract section 8).")

    def test_it_validates_and_reports_no_measurement(self, payload: dict[str, object]) -> None:
        """MR-2, and the heart of FR-007: unknown means empty, not a plausible guess."""
        dimensions = Dimensions.model_validate(payload)

        assert dimensions.source is DimensionSource.UNKNOWN
        assert dimensions.length_cm is None
        assert dimensions.width_cm is None
        assert dimensions.height_cm is None


class TestPreStreamFailureExamples:
    """The contract's section 6 — failures returned before the stream opens."""

    @pytest.fixture
    def bodies(self) -> list[dict[str, object]]:
        found: list[dict[str, object]] = []
        for block in _fenced_blocks(_contract_text(), "http"):
            if "HTTP/1.1" not in block:
                continue
            for line in block.splitlines():
                stripped = line.strip()
                if stripped.startswith("{") and '"code"' in stripped:
                    found.append(json.loads(stripped))
        assert found, "No pre-stream failure example found (contract section 6)."
        return found

    def test_every_body_validates_as_a_failure(self, bodies: list[dict[str, object]]) -> None:
        for body in bodies:
            ProductContentError.model_validate(body)

    def test_no_pre_stream_body_carries_a_status_field(
        self, bodies: list[dict[str, object]]
    ) -> None:
        """Before the stream opens the status line carries it; repeating it in the body would
        give the storefront two sources of truth that can disagree."""
        for body in bodies:
            assert "status" not in body, (
                f"A pre-stream failure body repeats the status: {body}. The status belongs on "
                "the status line on this path; only the `error` event carries it in the body."
            )

    def test_the_status_line_matches_the_code_in_the_body(self) -> None:
        """A 413 example whose body says `no_photo` would send the storefront chasing the wrong
        message. The two have to agree."""
        checked = 0
        for block in _fenced_blocks(_contract_text(), "http"):
            match = re.search(r"HTTP/1\.1 (\d{3})", block)
            if not match:
                continue
            body_line = next(
                (line.strip() for line in block.splitlines() if line.strip().startswith("{")),
                None,
            )
            if body_line is None:
                continue
            code = ErrorCode(json.loads(body_line)["code"])

            assert int(match.group(1)) == STATUS_BY_ERROR_CODE[code], (
                f"The example returns {match.group(1)} with code '{code.value}', but the "
                f"contract maps that code to {STATUS_BY_ERROR_CODE[code]}."
            )
            checked += 1

        assert checked >= 2, f"Expected at least two pre-stream failure examples, saw {checked}."


class TestTheExamplesAreActuallyChecked:
    """A guard on this file itself.

    Every test above would pass if the models silently accepted anything. This proves the
    validation has teeth, so a future loosening of the models cannot quietly make the whole
    file vacuous — which is what quickstart step A7 checks by hand.
    """

    def test_a_too_long_short_title_in_an_example_would_be_caught(self) -> None:
        with pytest.raises(ValidationError):
            _validate([(EventName.TITLES, {"short": "a" * 61, "long": "ok"})])

    def test_an_invented_unknown_dimension_in_an_example_would_be_caught(self) -> None:
        with pytest.raises(ValidationError):
            _validate(
                [
                    (
                        EventName.DIMENSIONS,
                        {
                            "length_cm": 20,
                            "width_cm": None,
                            "height_cm": None,
                            "source": "unknown",
                        },
                    )
                ]
            )

    def test_an_unknown_field_in_an_example_would_be_caught(self) -> None:
        with pytest.raises(ValidationError):
            _validate([(EventName.TITLES, {"short": "ok", "long": "ok", "medium": "oops"})])


def _validate_including_images(frames: list[Frame]) -> None:
    """Every frame's data, against the model that owns that event, images included."""
    combined = {**PAYLOAD_BY_EVENT, **PAYLOAD_BY_EVENT_WITH_IMAGES}
    for name, payload in frames:
        combined[name].model_validate(payload)


class TestEveryExampleStreamWithoutException:
    """EDI-160: *all* the examples are executable, not just the first of each kind.

    The per-section fixtures above each return the first block matching their criterion, which
    was fine while there was one stream per section. Version 1.1 added two more that also end in
    `done`, so without this class they would have been decorative — present in the prose and
    checked by nothing, which is precisely the drift this file exists to prevent.
    """

    def test_the_version_1_1_examples_were_added(self) -> None:
        """Guards the guard: a renamed section must not make the checks below pass vacuously."""
        blocks = _event_stream_blocks()
        with_images = [b for b in blocks if "event: image" in b]

        assert len(with_images) >= 2, (
            f"Expected at least two 1.1 example streams carrying images, found {len(with_images)}."
        )

    def test_every_frame_of_every_example_validates(self) -> None:
        for block in _event_stream_blocks():
            _validate_including_images(_parse_frames(block))

    def test_every_image_example_carries_decodable_bytes(self) -> None:
        """A `data_base64` that does not decode would be an example promising the impossible."""
        for block in _event_stream_blocks():
            for name, payload in _parse_frames(block):
                if name is EventName.IMAGE:
                    assert isinstance(payload["data_base64"], str)
                    assert base64.b64decode(payload["data_base64"], validate=True)

    def test_the_image_events_always_precede_done(self) -> None:
        """The compatibility promise of 1.1, asserted on the contract's own examples."""
        for block in _event_stream_blocks():
            names = [name for name, _ in _parse_frames(block)]
            if EventName.IMAGE not in names:
                continue
            assert names[-1] is EventName.DONE
            assert names.index(EventName.IMAGE_SUMMARY) > max(
                index for index, name in enumerate(names) if name is EventName.IMAGE
            )

    def test_every_summary_agrees_with_the_images_beside_it(self) -> None:
        """An example whose summary contradicted its own frames would teach the storefront a
        rule the service does not follow."""
        for block in _event_stream_blocks():
            frames = _parse_frames(block)
            summaries = [p for name, p in frames if name is EventName.IMAGE_SUMMARY]
            if not summaries:
                continue
            images = [p for name, p in frames if name is EventName.IMAGE]
            summary = ImageSummary.model_validate(summaries[0])

            assert summary.delivered == len(images), block
            assert summary.measurement_included == any(
                image["kind"] == "measurement" for image in images
            )

    def test_the_images_only_example_omits_the_text_results(self) -> None:
        """Contract 1.1 §9: a switched-off part is *absent*, not empty."""
        for block in _event_stream_blocks():
            names = [name for name, _ in _parse_frames(block)]
            if EventName.IMAGE in names and EventName.TITLES not in names:
                assert EventName.DESCRIPTION not in names
                assert EventName.OBJECTIONS not in names
                return
        pytest.fail("No example shows a run with images and no text results (contract 1.1 §9).")
