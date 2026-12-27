"""End-to-end: cross-origin access (User Story 3).

Read this before changing it. CORS is advisory: the server *labels* a response and the
browser is what enforces the label. A request from a disallowed origin still returns 200 with
a normal body -- so a test asserting "disallowed origin gets a non-200" fails against a
correct implementation, and "allowed origin gets 200" passes even with CORS entirely absent.
The only meaningful discriminator is the `access-control-allow-origin` response header.
"""

from collections.abc import Callable

from fastapi.testclient import TestClient

from catalog_ai.infrastructure.settings import Settings

ALLOW_ORIGIN_HEADER = "access-control-allow-origin"
STOREFRONT_DEV_ORIGIN = "http://localhost:3000"
UNLISTED_ORIGIN = "http://evil.example"


def test_cors_permits_only_configured_origins(
    make_settings: Callable[..., Settings],
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client(make_settings(cors_origins=STOREFRONT_DEV_ORIGIN))

    # --- An approved origin is labelled for ---------------------------------------------
    permitted = client.get("/health", headers={"Origin": STOREFRONT_DEV_ORIGIN})
    assert permitted.status_code == 200
    assert permitted.headers.get(ALLOW_ORIGIN_HEADER) == STOREFRONT_DEV_ORIGIN

    # --- An unlisted origin is not -------------------------------------------------------
    # Still 200 with a normal body, by design. The absence of the header is what makes a
    # browser refuse to hand that body to the page.
    refused = client.get("/health", headers={"Origin": UNLISTED_ORIGIN})
    assert refused.status_code == 200
    assert ALLOW_ORIGIN_HEADER not in refused.headers

    # --- An unset list permits nothing ----------------------------------------------------
    # Not a wildcard, and not a hardcoded fallback origin. The dangerous default is "*"; this
    # asserts we never reach for it.
    closed = make_client(make_settings())
    closed_response = closed.get("/health", headers={"Origin": STOREFRONT_DEV_ORIGIN})
    assert closed_response.status_code == 200
    assert ALLOW_ORIGIN_HEADER not in closed_response.headers
    assert closed_response.headers.get(ALLOW_ORIGIN_HEADER) != "*"

    # --- Changing the list needs only configuration -----------------------------------------
    # A different environment yields a different answer, with no source change in between.
    rehomed = make_client(make_settings(cors_origins="https://shop.example,https://admin.example"))
    assert (
        rehomed.get("/health", headers={"Origin": "https://admin.example"}).headers.get(
            ALLOW_ORIGIN_HEADER
        )
        == "https://admin.example"
    )
    assert (
        ALLOW_ORIGIN_HEADER
        not in rehomed.get("/health", headers={"Origin": STOREFRONT_DEV_ORIGIN}).headers
    )
