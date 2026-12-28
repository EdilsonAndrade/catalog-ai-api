"""Application composition: middleware, routers, and the ASGI app."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from catalog_ai.api.dependencies import get_settings
from catalog_ai.api.routers import health, product_content
from catalog_ai.infrastructure.settings import Settings
from catalog_ai.infrastructure.version import get_release


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    `settings` is injectable because the CORS middleware is configured when the app is built,
    not per request -- so a dependency override cannot reach it. A test that needs a specific
    set of allowed origins has to pass them here.
    """
    resolved = settings if settings is not None else get_settings()

    app = FastAPI(
        title="Catalog AI API",
        version=get_release(),
        description="AI service for the store catalog. The storefront owns the data.",
    )

    # An empty allowed-origin list permits no cross-origin request at all. Never "*", and
    # never a hardcoded fallback origin: the list comes from configuration or it is empty.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.cors_origin_list),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(product_content.router)
    return app


app = create_app()
