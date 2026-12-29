"""Configuration, read from the environment.

Lives in `infrastructure` because reading the environment is reaching outside the process:
putting it in `domain` or `application` would be the first inward-pointing dependency
violation, in the very feature that exists to establish the rule.
"""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "claude-sonnet-5-6"

DEFAULT_IMAGE_MODEL = "gemini-2.5-flash-image"
"""The image provider's model, chosen in research.md §1 for reference-driven editing.

A default here rather than a literal in the adapter, so FR-038 holds: the model id is
configuration, and no logic names a model.
"""

DEFAULT_IMAGE_CONCURRENCY = 3
"""How many images to generate at once.

Per-environment rather than a domain constant: it trades provider rate limits against wall-clock
time, which is an operational concern. How *many* images a run produces is the product decision,
and that lives in `domain.product_image`.
"""


class Settings(BaseSettings):
    """The service's resolved configuration.

    Every value is optional so the service starts, answers `/health` and runs its whole test
    suite with nothing configured at all. Only the model adapter actually needs a credential.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        populate_by_name=True,
        extra="ignore",
    )

    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ANTHROPIC_API_KEY",
        description="Credential for the model provider. Absent is a valid state.",
    )
    model: str = Field(
        default=DEFAULT_MODEL,
        validation_alias="CATALOG_AI_MODEL",
        description="Model id used by the provider adapter.",
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="GEMINI_API_KEY",
        description=(
            "Credential for the image provider. Absent is a valid state: the service still "
            "starts and still generates text, and image generation reports itself unavailable "
            "rather than failing when it is asked for (FR-028)."
        ),
    )
    image_model: str = Field(
        default=DEFAULT_IMAGE_MODEL,
        validation_alias="CATALOG_AI_IMAGE_MODEL",
        description="Model id used by the image adapter.",
    )
    image_concurrency: int = Field(
        default=DEFAULT_IMAGE_CONCURRENCY,
        ge=1,
        validation_alias="CATALOG_AI_IMAGE_CONCURRENCY",
        description="How many images may be generated at once.",
    )
    cors_origins: str = Field(
        default="",
        validation_alias="CATALOG_AI_CORS_ORIGINS",
        description=(
            "Comma-separated origins allowed to call this service from a browser. "
            "Deliberately a string, not a list: pydantic-settings JSON-decodes list-typed "
            "fields before any validator runs, so a plain list[str] would reject "
            "'http://localhost:3000'. Parsed by cors_origin_list."
        ),
    )

    @property
    def cors_origin_list(self) -> tuple[str, ...]:
        """The allowed origins, parsed.

        An unset or empty variable yields an empty tuple, which permits no cross-origin
        request at all -- never a wildcard and never a hardcoded fallback origin.
        """
        return tuple(origin.strip() for origin in self.cors_origins.split(",") if origin.strip())

    @property
    def provider_credential_configured(self) -> bool:
        """Whether a usable provider credential is present.

        Presence of configuration only. Never validated against the provider, which would
        mean a network call -- see the /health contract.
        """
        return self.anthropic_api_key is not None and bool(
            self.anthropic_api_key.get_secret_value()
        )

    @property
    def image_provider_configured(self) -> bool:
        """Whether a usable image-provider credential is present.

        Presence only, never validated against the provider -- the same rule as
        `provider_credential_configured`, for the same reason: checking would mean a network
        call, and `/health` promises not to make one.

        This is what FR-028 is read from: with no key, the panel is told image generation is
        unavailable instead of offering a switch that fails when pressed.
        """
        return self.gemini_api_key is not None and bool(self.gemini_api_key.get_secret_value())
