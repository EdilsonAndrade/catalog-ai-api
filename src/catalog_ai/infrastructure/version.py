"""The release identifier, read from installed distribution metadata."""

from importlib.metadata import version

DISTRIBUTION_NAME = "catalog-ai"


def get_release() -> str:
    """Return the installed release of this service.

    Reads the version from the installed distribution's metadata, which uv generates from
    pyproject.toml -- so pyproject.toml stays the single place a human edits the version, with
    no second copy to drift.

    A `PackageNotFoundError` is deliberately left to surface. The project must be installed
    (`uv sync`), not merely on `sys.path`; a silent fallback string would report a version
    nobody set and defeat the single-source-of-truth guarantee entirely.
    """
    return version(DISTRIBUTION_NAME)
