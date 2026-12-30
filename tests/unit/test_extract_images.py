"""Unit test: the helper that turns a saved event stream into files a person can open.

Quickstart step 3 depends on it, which makes it part of the human validation flow Principle V
requires -- a broken extractor would stop the manual check before it started, and "I could not
look at the images" is a bad reason for a feature to stall.
"""

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.extract_images import images_in, main  # noqa: E402

SCENE = b"\xff\xd8\xff-scene-bytes"
MEASURE = b"\xff\xd8\xff-measure-bytes"


def _frame(kind: str, position: int, data: bytes) -> str:
    payload = (
        f'{{"kind":"{kind}","position":{position},"media_type":"image/jpeg",'
        f'"data_base64":"{base64.b64encode(data).decode()}"}}'
    )
    return f"event: image\ndata: {payload}\n\n"


def _dump(*frames: str) -> str:
    head = (
        'event: titles\ndata: {"short":"Suporte","long":"Suporte de Headset"}\n\n'
        'event: description\ndata: {"chunk":"Um suporte."}\n\n'
    )
    tail = "event: done\ndata: {}\n\n"
    return head + "".join(frames) + tail


def test_every_image_is_found_with_its_position_and_kind() -> None:
    found = images_in(_dump(_frame("scene", 0, SCENE), _frame("measurement", 3, MEASURE)))

    assert found == [(0, "scene", SCENE), (3, "measurement", MEASURE)]


def test_the_text_events_are_ignored() -> None:
    """A dump is mostly text. Picking base64 out of it by pattern would find the wrong things."""
    assert images_in(_dump()) == []


def test_a_dump_with_no_images_writes_nothing_and_exits_cleanly(tmp_path: Path) -> None:
    """A text-only run is an ordinary outcome, not an error for the person running the flow."""
    dump = tmp_path / "run.txt"
    dump.write_text(_dump(), encoding="utf-8")
    out = tmp_path / "saida"

    assert main(["extract_images.py", str(dump), str(out)]) == 0
    assert not out.exists(), "nothing to write means no directory is created"


def test_each_image_is_written_with_a_name_that_says_what_it_is(tmp_path: Path) -> None:
    dump = tmp_path / "run.txt"
    dump.write_text(
        _dump(_frame("scene", 1, SCENE), _frame("measurement", 3, MEASURE)), encoding="utf-8"
    )
    out = tmp_path / "saida"

    assert main(["extract_images.py", str(dump), str(out)]) == 0

    assert (out / "1-scene.jpg").read_bytes() == SCENE
    assert (out / "3-measurement.jpg").read_bytes() == MEASURE
    assert sorted(path.name for path in out.iterdir()) == ["1-scene.jpg", "3-measurement.jpg"]


def test_one_unreadable_frame_does_not_cost_the_others(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dump with one bad frame still has good images in it, and the person wants those."""
    broken = 'event: image\ndata: {"kind":"scene","position":0,"data_base64":"not base64!!"}\n\n'
    dump = tmp_path / "run.txt"
    dump.write_text(_dump(broken, _frame("scene", 1, SCENE)), encoding="utf-8")
    out = tmp_path / "saida"

    assert main(["extract_images.py", str(dump), str(out)]) == 0

    assert (out / "1-scene.jpg").read_bytes() == SCENE
    assert "skipping an unreadable image frame" in capsys.readouterr().err


def test_a_missing_dump_is_reported_rather_than_traced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["extract_images.py", str(tmp_path / "absent.txt"), str(tmp_path / "out")])

    assert code == 1
    assert "no such file" in capsys.readouterr().err


def test_wrong_arguments_print_the_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["extract_images.py"]) == 2
    assert "usage:" in capsys.readouterr().err
