"""Failures the application layer raises, and the words the seller is allowed to see.

Imports nothing but the domain, like everything else in this layer; the guard in
tests/unit/test_architecture.py keeps it that way.
"""

from catalog_ai.domain.product_content import ErrorCode

SAFE_FAILURE_MESSAGE = "A geração falhou. Tente de novo em alguns instantes."
"""The one message a provider failure shows the seller.

Fixed text rather than anything derived from the provider's own answer. FR-022: a provider error
string can carry a URL, a request id, a model name or the words of a credential, and the panel
shows whatever it is given.
"""


class ProviderFailure(Exception):
    """The model provider failed, timed out, or answered in a shape that cannot be read.

    Always maps to `ErrorCode.PROVIDER_FAILED` and status 502. Which of the two delivery paths
    it takes depends only on whether the stream had already opened -- the API layer decides
    that, not this exception.

    `reason` is the engineer's half: it may name the provider's stop reason or its error text
    and is written to the log. `message` is the seller's half and is the only part that ever
    reaches a response body. `str(exc)` is deliberately the *safe* message, so that writing
    `str(exc)` into a response -- the obvious mistake -- leaks nothing.
    """

    code = ErrorCode.PROVIDER_FAILED

    def __init__(self, reason: str, *, message: str = SAFE_FAILURE_MESSAGE) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
