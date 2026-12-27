"""Use case: turn a prompt into text through whichever model adapter is wired in."""

from catalog_ai.application.ports import LlmPort


def generate_text(llm: LlmPort, prompt: str) -> str:
    """Ask the model for text.

    Depends on the port and never on an adapter, which is what makes substituting a stand-in
    a change in test code alone. This module imports no provider SDK -- enforced by the guard
    in tests/unit/test_architecture.py, not by anyone remembering.
    """
    return llm.generate_text(prompt)
