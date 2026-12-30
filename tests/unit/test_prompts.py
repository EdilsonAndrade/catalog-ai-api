"""The prompt-file loader: the only thing standing between a prompt and the adapter.

Principle III requires prompts to be versioned files rather than strings in logic, which makes
the loader a single point of failure: a renamed file, a typo in a name or a prompt that was
emptied by a bad merge would otherwise reach the provider as an empty system instruction and come
back as confident nonsense. So the loader fails loudly instead, and these tests say so.

The two real prompt files are loaded by name here, which is what makes "the file exists and is not
empty" an assertion the suite makes on every run rather than something a reviewer has to check.
"""

import re
from pathlib import Path

import pytest

from catalog_ai.infrastructure.prompts import (
    DESCRIPTION_PROMPT,
    FACTS_PROMPT,
    MEASURE_IMAGE_PROMPT,
    PROMPTS_DIR,
    SCENE_IMAGE_PROMPT,
    PromptNotFound,
    load_prompt,
)


@pytest.fixture(autouse=True)
def _clear_prompt_cache() -> None:
    """The loader caches per process; a cached read would hide the disk-access assertions."""
    load_prompt.cache_clear()


@pytest.mark.parametrize(
    "name",
    [FACTS_PROMPT, DESCRIPTION_PROMPT, SCENE_IMAGE_PROMPT, MEASURE_IMAGE_PROMPT],
)
def test_each_real_prompt_loads_as_non_empty_text(name: str) -> None:
    text = load_prompt(name)

    assert text.strip(), f"{name} is empty; an empty system instruction is worse than none"
    # The version belongs in the filename, so a changed prompt is a new file and a readable diff.
    # Any version will do — what matters is that there is one. Pinning this to `.v1` would mean
    # the first real revision of a prompt fails a test that was never about the number.
    assert re.search(r"\.v\d+$", name), f"{name} has no version in its filename"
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


@pytest.mark.parametrize("name", [SCENE_IMAGE_PROMPT, MEASURE_IMAGE_PROMPT])
def test_each_image_prompt_carries_the_fidelity_rule(name: str) -> None:
    """EDI-160: the one rule the whole feature rests on must be *in the file*.

    FR-008 to FR-010 are not enforceable in code -- nothing here can verify that a returned
    image preserved the product. The instruction is the only mechanism, which makes its presence
    in the prompt file a thing worth asserting: a merge that drops the paragraph would otherwise
    be invisible until a seller published a recoloured product.
    """
    text = load_prompt(name).lower()

    # The product is not to be altered, and only the surroundings may change.
    assert "não altere o produto" in text
    # Nothing written on the image: a model-written measurement is the defect FR-041 forbids.
    assert "sem texto" in text or "não escreva nada na imagem" in text
    # Square, because the contract promises a square image and the crop should not have to save it.
    assert "1:1" in text


def test_the_measurement_prompt_forbids_every_invented_scale_reference() -> None:
    """FR-042: a tape measure or an everyday object in shot would be a fabricated measurement.

    The figures are drawn afterwards from the size actually established, so anything in the
    photograph that implies a size is a second, unverified claim about the same product.
    """
    text = load_prompt(MEASURE_IMAGE_PROMPT).lower()

    for forbidden in ("trena", "régua", "fita métrica", "moeda", "mão"):
        assert forbidden in text, f"the prompt should name {forbidden!r} as forbidden"
    assert "sem objeto de comparação" in text


# The seller asked for this on 2026-12-30: buyers react badly to "impresso em 3D" in a listing,
# so the sales text must not name the manufacturing process at all. It is a prompt rule, which
# makes it the easiest kind of rule to lose in a later edit — hence a test on the file itself.
PROCESS_WORDS = ("impresso em 3d", "impressão 3d", "filamento", "pla")


@pytest.mark.parametrize("name", [FACTS_PROMPT, DESCRIPTION_PROMPT])
def test_the_text_prompts_forbid_naming_the_manufacturing_process(name: str) -> None:
    text = load_prompt(name).lower()

    # The rule has to be stated, not merely implied by the absence of the words.
    assert "processo de fabricação" in text or "não cite o processo" in text, (
        f"{name} must tell the model not to name the manufacturing process"
    )
    for word in PROCESS_WORDS:
        # `\b` so "pla" does not match inside "plano" and pass by accident.
        assert re.search(rf"\b{re.escape(word)}\b", text), (
            f"{name} should name '{word}' as something to avoid, so the model recognises it"
        )


@pytest.mark.parametrize("name", [FACTS_PROMPT, DESCRIPTION_PROMPT])
def test_no_worked_example_still_shows_the_process_as_good_writing(name: str) -> None:
    """The examples are what the model copies, so a "good" one naming 3D would defeat the rule."""
    for line in load_prompt(name).splitlines():
        lowered = line.lower()
        if not lowered.startswith("**bom:**"):
            continue
        for word in PROCESS_WORDS:
            assert not re.search(rf"\b{re.escape(word)}\b", lowered), (
                f"{name} offers '{line.strip()}' as good writing"
            )
