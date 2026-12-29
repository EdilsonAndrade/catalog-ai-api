"""Write the images out of a saved event stream, so a person can look at them.

Quickstart step 3 needs this: the whole point of the manual flow is comparing the generated
photographs against the seller's own, and the images arrive base64-encoded inside an SSE dump that
no image viewer can open.

Usage:

    uv run python -I scripts/extract_images.py run3.txt ./saida

Writes `<outdir>/<position>-<kind>.jpg` for every `image` event found, prints one line per file
and a summary, and says nothing about the text events.

Deliberately standalone: it imports nothing from `catalog_ai`, so it keeps working against a dump
taken from a deployed service at a different version, which is exactly when a person most wants to
look at what arrived.
"""

import base64
import binascii
import json
import sys
from pathlib import Path


def images_in(dump: str) -> list[tuple[int, str, bytes]]:
    """Every image in an SSE dump, as `(position, kind, bytes)`.

    Parses the frames rather than regex-hunting for base64: an `event:` line followed by a
    `data:` line is the whole format, and a loose parser would silently skip a malformed frame
    that a person needs to see.

    Frames that are not images are ignored, including `titles` and `description`. A frame whose
    payload is not valid JSON, or whose base64 does not decode, is reported on stderr and skipped
    rather than aborting -- a dump with one bad frame still has good images in it.
    """
    found: list[tuple[int, str, bytes]] = []
    pending: str | None = None

    for raw_line in dump.splitlines():
        line = raw_line.strip()
        if line.startswith("event:"):
            pending = line.removeprefix("event:").strip()
        elif line.startswith("data:") and pending == "image":
            try:
                payload = json.loads(line.removeprefix("data:").strip())
                data = base64.b64decode(payload["data_base64"], validate=True)
            except (json.JSONDecodeError, KeyError, binascii.Error, ValueError) as exc:
                print(f"skipping an unreadable image frame: {exc}", file=sys.stderr)
                pending = None
                continue
            found.append((int(payload["position"]), str(payload["kind"]), data))
            pending = None
        elif line.startswith("data:"):
            pending = None

    return found


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"usage: {Path(argv[0]).name} <sse-dump> <output-directory>", file=sys.stderr)
        return 2

    dump_path, out_dir = Path(argv[1]), Path(argv[2])
    if not dump_path.is_file():
        print(f"no such file: {dump_path}", file=sys.stderr)
        return 1

    images = images_in(dump_path.read_text(encoding="utf-8", errors="replace"))
    if not images:
        print(f"no image events in {dump_path}")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    for position, kind, data in sorted(images):
        target = out_dir / f"{position}-{kind}.jpg"
        target.write_bytes(data)
        print(f"{target}  ({len(data):,} bytes)")

    measurements = sum(1 for _, kind, _ in images if kind == "measurement")
    print(
        f"\n{len(images)} image(s) written to {out_dir}"
        f" ({len(images) - measurements} scene, {measurements} measurement)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
