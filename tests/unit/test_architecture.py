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
#: or an I/O library. `fastapi.responses` is caught by `fastapi`.
FORBIDDEN_TOP_LEVEL = frozenset(
    {"fastapi", "starlette", "anthropic", "httpx", "requests", "os", "pathlib"}
)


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
