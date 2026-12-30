"""Unit test: the deployment entry point serves the real application.

`app.py` at the repository root exists so a Python host can find the ASGI application by
filename. It is three lines of plumbing, which is exactly the kind of file that breaks
silently: rename `create_app`, move the composition point, and nothing fails until a deploy
answers 404 on every route.

This covers behaviour, not shape: what matters is that the object the host will serve is the
service, with its routes on it, rather than an empty application that starts cleanly and does
nothing.
"""

import app as entrypoint
from fastapi import FastAPI


def test_entrypoint_exposes_the_services_routes() -> None:
    """The deployed object is this service, reachable at the paths the contract promises.

    Read through the OpenAPI schema rather than `app.routes`: FastAPI keeps an included
    router as a single entry there, so walking that list sees the wrappers and not the paths
    inside them.
    """
    assert isinstance(entrypoint.app, FastAPI)

    paths = set(entrypoint.app.openapi()["paths"])
    assert "/health" in paths
    assert "/v1/product-content" in paths
