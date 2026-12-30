"""Unit test: the inward-pointing dependency rule, enforced automatically.

Reads the layers' own source with `ast` rather than importing them and inspecting
`sys.modules`. Importing only reveals what a test run happens to execute, so a forbidden
import in a module no test touches would pass silently. `ast` sees every import statement
whether or not it ever runs -- including one buried in a function body.

Two rules are checked: which of our own layers a layer may import, and which third-party or
I/O modules it must not.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

PACKAGE = "catalog_ai"
PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "src" / PACKAGE

#: For each guarded layer, the only layers of this package it may import from.
ALLOWED_LAYERS = {
    "domain": frozenset({"domain"}),
    "application": frozenset({"domain", "application"}),
}

#: Top-level modules the guarded layers must never import: a web framework, a provider SDK,
#: or an I/O library. `fastapi.responses` is caught by `fastapi`, `google.genai` by `google`,
#: and `PIL.Image` by `PIL`.
FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "fastapi",
        "starlette",
        "anthropic",
        "httpx",
        "requests",
        "os",
        "pathlib",
        # EDI-160's two new dependencies. The image provider and the image library are
        # infrastructure, and the rules about how many images a run produces must stay
        # testable without either of them installed.
        "google",
        "PIL",
    }
)

#: Third-party modules that may be imported by exactly one module each. A dependency with one
#: import site can be replaced by editing one file; one that has leaked across the codebase
#: cannot, which is what Principle I's "external services behind a port" is protecting against.
SINGLE_IMPORT_SITE = {
    "anthropic": "infrastructure/anthropic_llm.py",
    "google": "infrastructure/gemini_images.py",
    "PIL": "infrastructure/image_pipeline.py",
}


def _imported_names(source: Path) -> Iterator[tuple[int, str]]:
    """Yield (line, absolute dotted name) for every import anywhere in `source`.

    Relative imports are resolved against the file's own package, so `from ...infrastructure`
    is judged exactly like its absolute spelling. Imported names are included, so
    `from catalog_ai import infrastructure` is seen as `catalog_ai.infrastructure`.
    """
    package = source.parent.relative_to(PACKAGE_ROOT.parent).parts
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"), filename=str(source))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            prefix = [*base, *([node.module] if node.module else [])]
            for alias in node.names:
                yield node.lineno, ".".join([*prefix, alias.name])


def _is_forbidden(layer: str, name: str) -> bool:
    top_level, *rest = name.split(".")
    if top_level == PACKAGE:
        # A bare `import catalog_ai` names no layer, so it is refused too.
        return not rest or rest[0] not in ALLOWED_LAYERS[layer]
    return top_level in FORBIDDEN_TOP_LEVEL


def test_inward_layers_import_nothing_forbidden() -> None:
    violations: list[str] = []

    for layer in ALLOWED_LAYERS:
        sources = sorted((PACKAGE_ROOT / layer).rglob("*.py"))
        # A guard that silently inspects nothing is worse than no guard: it reports success.
        assert sources, f"No sources found for {layer!r}; the guard would pass vacuously."
        for source in sources:
            path = source.relative_to(PACKAGE_ROOT).as_posix()
            violations += [
                f"{path}:{line} imports {name}"
                for line, name in _imported_names(source)
                if _is_forbidden(layer, name)
            ]

    assert not violations, "Dependencies must point inward only:\n  " + "\n  ".join(violations)


def test_each_provider_dependency_has_exactly_one_import_site() -> None:
    """EDI-160: a dependency reached from one file can be swapped by editing that file.

    The feature adds two third-party dependencies, and the plan's whole fallback position -- if
    Gemini turns out to drift on the product, change the provider behind the port -- rests on
    there being exactly one place that knows about it. Pillow is the same story for the image
    work. A second import site anywhere would quietly cost us that, and nothing else in the
    suite would notice.
    """
    offenders: list[str] = []

    for module, expected_site in SINGLE_IMPORT_SITE.items():
        sites = sorted(
            source.relative_to(PACKAGE_ROOT).as_posix()
            for source in PACKAGE_ROOT.rglob("*.py")
            if any(name.split(".")[0] == module for _, name in _imported_names(source))
        )
        if sites != [expected_site]:
            offenders.append(
                f"{module} imported by {sites or ['nothing']}, expected [{expected_site}]"
            )

    assert not offenders, "Each provider dependency gets one import site:\n  " + "\n  ".join(
        offenders
    )


# --------------------------------------------------------------------------------------
# T045: the modules EDI-160 added, named rather than merely covered by the sweep above.
# --------------------------------------------------------------------------------------

#: Each new module, with what it is specifically forbidden to reach for. The sweep above
#: already covers these; naming them means a failure says *which* promise broke, rather than
#: "a module in application imports something it should not".
NEW_MODULE_RULES = {
    "domain/product_image.py": frozenset({"fastapi", "google", "PIL", "anthropic", "httpx"}),
    "application/use_cases/generate_product_images.py": frozenset(
        {"fastapi", "google", "PIL", "anthropic", "httpx"}
    ),
}


def test_the_image_rules_depend_on_nothing_that_has_to_be_installed() -> None:
    """The counts, the ceiling and the measurement rule stay testable on their own.

    This is what makes `test_product_image_rules.py` able to assert the whole of User Story 4
    and 5's logic without a provider SDK, an image library or a web framework present.
    """
    for relative, forbidden in NEW_MODULE_RULES.items():
        source = PACKAGE_ROOT / relative
        assert source.exists(), f"{relative} has moved; this guard needs updating"

        offenders = {
            name.split(".")[0]
            for _, name in _imported_names(source)
            if name.split(".")[0] in forbidden
        }
        assert offenders == set(), f"{relative} imports {sorted(offenders)}"


def test_the_image_pipeline_is_still_the_only_place_pillow_is_used() -> None:
    """Restated for the overlay, which is the second reason to reach for a drawing library.

    `draw_measurement_overlay` was the obvious place for a second `from PIL import ImageDraw`
    somewhere more convenient; keeping it here is what keeps the fallback in plan.md real.
    """
    users = {
        str(source.relative_to(PACKAGE_ROOT)).replace("\\", "/")
        for source in PACKAGE_ROOT.rglob("*.py")
        for _, name in _imported_names(source)
        if name.split(".")[0] == "PIL"
    }

    assert users == {SINGLE_IMPORT_SITE["PIL"]}


def test_the_drawing_entry_points_both_live_in_that_one_module() -> None:
    """Both halves of the image pipeline, so neither drifts into a layer that may not draw."""
    pipeline = (PACKAGE_ROOT / "infrastructure" / "image_pipeline.py").read_text(encoding="utf-8")

    assert "def normalise(" in pipeline
    assert "def draw_measurement_overlay(" in pipeline
