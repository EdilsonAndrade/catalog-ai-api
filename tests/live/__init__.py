"""Tests that reach the real model provider. Never run by a bare `uv run pytest`.

A directory of its own rather than a marker inside `tests/integration`: Principle III requires
evaluations against a live model to run as a separate step, and a directory makes "separate"
structural instead of a convention someone has to remember. One copied decorator or one missing
`skipif` in a shared directory would turn a routine test run into billed API calls.

Run them deliberately:

    RUN_LIVE_TESTS=1 uv run pytest tests/live -v
"""
