"""Deployment entry point: the ASGI application, found by its filename.

Vercel's Python runtime detects FastAPI from the dependency declared in `pyproject.toml`
and then looks for the application in a fixed set of filenames -- `app.py` among them --
at the repository root. It serves the variable named `app` that it finds there.

This module exists only to be that file. The service's real composition point stays
`src/catalog_ai/api/app.py`, and nothing here knows anything about the application: a
deployment target must not become a second place where the app is assembled.

The `sys.path` insert covers the case where the build installs the declared dependencies
but not this project itself, which would leave `src/` off the import path and the package
unimportable. It is a no-op whenever `catalog_ai` is already importable -- locally, where
`uv sync` installs the project, and in any build that does the same.
"""

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# Must follow the path insert above, which is the whole point of this module.
from catalog_ai.api.app import app  # noqa: E402

__all__ = ["app"]
