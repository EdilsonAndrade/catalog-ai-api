"""Integration: the use case reaching a model provider through the port (User Story 2).

The only boundary this feature crosses. No network, no credential, no cost.
"""

from catalog_ai.application.ports import LlmPort
from catalog_ai.application.use_cases.generate_text import generate_text
from catalog_ai.infrastructure.anthropic_llm import AnthropicLlm
from catalog_ai.infrastructure.settings import Settings
from tests.fakes import StubLlm


def test_generate_text_crosses_the_boundary_through_the_port() -> None:
    stub = StubLlm(response="a canned answer")

    result = generate_text(stub, "describe this product")

    assert result == "a canned answer"
    assert stub.prompts == ["describe this product"]

    # The stand-in satisfied the port structurally: nothing in application/ was changed or
    # subclassed to accept it, which is the substitution requirement.
    assert isinstance(stub, LlmPort)

    # And the real adapter satisfies the same port, so the stand-in is a faithful substitute
    # rather than a convenient fiction. Constructing it touches no network and needs no
    # credential -- the client is only built on first call.
    adapter = AnthropicLlm(Settings(_env_file=None))
    assert isinstance(adapter, LlmPort)
