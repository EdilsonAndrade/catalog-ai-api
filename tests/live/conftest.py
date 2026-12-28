"""The guard for `tests/live`: nothing here runs unless it was asked for by name.

The switch is checked in an autouse fixture rather than at collection time on purpose. Skipping
at collection would hide the tests entirely, so nobody could see what the live step covers;
skipping in a fixture leaves them visible and reported as skipped, which is what CI should show.
"""

import os
from collections.abc import Iterator

import pytest

RUN_LIVE_TESTS_ENV_VAR = "RUN_LIVE_TESTS"
"""Set to exactly "1" to allow these tests to contact the provider."""


def live_tests_enabled() -> bool:
    """Whether the operator asked for live tests on this run."""
    return os.getenv(RUN_LIVE_TESTS_ENV_VAR) == "1"


@pytest.fixture(autouse=True)
def _require_live_tests_opt_in() -> Iterator[None]:
    """Skip every test in this directory unless RUN_LIVE_TESTS=1.

    Autouse and declared in this directory's own conftest, so it applies to every test file
    added here later without that file having to remember anything.
    """
    if not live_tests_enabled():
        pytest.skip(
            f"Live provider tests are opt-in and cost real money. "
            f"Set {RUN_LIVE_TESTS_ENV_VAR}=1 to run them."
        )
    yield
