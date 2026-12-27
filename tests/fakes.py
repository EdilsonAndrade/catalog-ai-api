"""Stand-ins for the model provider. No credential, no network, no cost.

Both satisfy `LlmPort` structurally, without importing or inheriting from it. They live at
the test root rather than inside one level because all three levels may need them, and
duplicating a stand-in per level is exactly the drift this feature exists to prevent.
"""


class RaisingLlm:
    """Satisfies LlmPort, but fails loudly if anything actually calls it.

    For places where contacting the provider would itself be the bug -- `GET /health` above
    all. A stand-in that merely counts calls passes just as happily when the test forgets to
    assert on the count; this one turns an accidental provider call into a failure whose
    traceback points at the caller.
    """

    def generate_text(self, prompt: str) -> str:
        raise AssertionError(
            f"The model provider was contacted when it must not be. Prompt: {prompt!r}"
        )


class StubLlm:
    """Satisfies LlmPort by returning a canned response, recording what it was asked."""

    def __init__(self, response: str = "stub response") -> None:
        self.response = response
        self.prompts: list[str] = []

    def generate_text(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response
