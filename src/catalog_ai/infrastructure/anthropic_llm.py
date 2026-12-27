"""The Anthropic adapter: the one place this service talks to a model provider."""

from anthropic import Anthropic
from anthropic.types import MessageParam

from catalog_ai.infrastructure.settings import Settings

MAX_TOKENS = 1024


class AnthropicLlm:
    """Satisfies `LlmPort` by calling the Anthropic Messages API.

    The client is built on first use rather than in `__init__`, so importing this module and
    starting the service need no credential. That is what lets the whole test suite, and a
    bare `uv sync`, work with nothing configured.

    Deliberately unexercised by the automated suite: no test may call a live model. It is
    verified by hand -- see quickstart.md step 9.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Anthropic | None = None

    def _get_client(self) -> Anthropic:
        if self._client is None:
            key = self._settings.anthropic_api_key
            if key is None or not key.get_secret_value():
                raise RuntimeError(
                    "ANTHROPIC_API_KEY is not configured, so the model provider cannot be "
                    "reached. GET /health reports this as anthropic_api_key_configured=false."
                )
            self._client = Anthropic(api_key=key.get_secret_value())
        return self._client

    def generate_text(self, prompt: str) -> str:
        """Send `prompt` to the configured model and return its text response."""
        messages: list[MessageParam] = [{"role": "user", "content": prompt}]
        message = self._get_client().messages.create(
            model=self._settings.model,
            max_tokens=MAX_TOKENS,
            messages=messages,
        )
        parts: list[str] = []
        for block in message.content:
            if block.type == "text":
                parts.append(block.text)
        return "".join(parts)
