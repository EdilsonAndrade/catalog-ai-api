"""The prompt-file loader: the only thing standing between a prompt and the adapter.

Principle III requires prompts to be versioned files rather than strings in logic, which makes
the loader a single point of failure: a renamed file, a typo in a name or a prompt that was
emptied by a bad merge would otherwise reach the provider as an empty system instruction and come
back as confident nonsense. So the loader fails loudly instead, and these tests say so.

The two real prompt files are loaded by name here, which is what makes "the file exists and is not
empty" an assertion the suite makes on every run rather than something a reviewer has to check.
"""

from pathlib import Path

import pytest

from catalog_ai.infrastructure.prompts import (
    DESCRIPTION_PROMPT,
    FACTS_PROMPT,
    PROMPTS_DIR,
    PromptNotFound,
    load_prompt,
)


@pytest.fixture(autouse=True)
def _clear_prompt_cache() -> None:
    """The loader caches per process; a cached read would hide the disk-access assertions."""
    load_prompt.cache_clear()


@pytest.mark.parametrize("name", [FACTS_PROMPT, DESCRIPTION_PROMPT])
def test_each_real_prompt_loads_as_non_empty_text(name: str) -> None:
    text = load_prompt(name)

    assert text.strip(), f"{name} is empty; an empty system instruction is worse than none"
    # The version belongs in the filename, so a changed prompt is a new file and a readable diff.
    assert name.endswith(".v1")
    assert (PROMPTS_DIR / f"{name}.md").is_file()


def test_an_unknown_prompt_name_raises_rather_than_returning_nothing() -> None:
    with pytest.raises(PromptNotFound) as caught:
        load_prompt("product_content_facts.pt-BR.v99")

    # The message names the file it looked for, because "prompt not found" with no path sends
    # the reader hunting through four layers for which name was wrong.
    assert "product_content_facts.pt-BR.v99.md" in str(caught.value)


def test_an_empty_prompt_file_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A file emptied by a bad merge is a missing prompt, not a prompt with nothing to say."""
    monkeypatch.setattr("catalog_ai.infrastructure.prompts.PROMPTS_DIR", tmp_path)
    (tmp_path / "vazio.v1.md").write_text("   \n\n", encoding="utf-8")

    with pytest.raises(PromptNotFound):
        load_prompt("vazio.v1")


def test_the_loader_reads_each_file_from_disk_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both calls happen per request; re-reading two files from disk every time is waste."""
    reads: list[str] = []
    real_read_text = Path.read_text

    def _counting_read_text(self: Path, *args: object, **kwargs: object) -> str:
        reads.append(self.name)
        return real_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", _counting_read_text)

    first = load_prompt(FACTS_PROMPT)
    second = load_prompt(FACTS_PROMPT)

    assert first == second
    assert reads == [f"{FACTS_PROMPT}.md"]
