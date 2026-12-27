"""Configuration, read from the environment.

Lives in `infrastructure` because reading the environment is reaching outside the process:
putting it in `domain` or `application` would be the first inward-pointing dependency
violation, in the very feature that exists to establish the rule.
"""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "claude-sonnet-5-6"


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
