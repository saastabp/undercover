"""Each package's modules sit in layers, and import only from the layers below.

A module may import from any layer below its own, never from its own layer or
one above, which also rules out import cycles. Every module needs a layer, so a
new module has to be given a place here before these tests pass. Tests are left
out, and so is an empty package ``__init__.py``. Imports made only for type
checking, or inside a function, count like any other.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Each package's layers, top to bottom. A package's ``__init__.py`` that holds
# code is named for its package, such as ``routes``.
LAYERS = {
    "backend": [
        {"openapi"},
        {"main", "reset"},
        {"routes.claims", "routes.records", "routes.documents", "routes.runs"},
        {"routes"},
        {"claims", "runs", "records", "documents"},
        {"schemas", "errors", "db", "logs"},
    ],
    "agent": [
        {"__main__"},
        {"queue"},
        {"main"},
        {"report"},
        {"api", "llm"},
    ],
}


def _modules_of(package: str) -> dict[str, Path]:
    """Find a package's modules, named within the package, leaving out its tests."""
    found = {}
    base = ROOT / package
    for path in sorted(base.rglob("*.py")):
        parts = path.relative_to(base).with_suffix("").parts
        if "tests" in parts:
            continue
        if parts[-1] == "__init__":
            if not path.read_text().strip():
                continue
            parts = parts[:-1]
        found[".".join(parts)] = path
    return found


def _resolve(parts: list[str], modules: set[str]) -> str | None:
    """Find the module that a dotted name within the package belongs to."""
    for end in range(len(parts), 0, -1):
        name = ".".join(parts[:end])
        if name in modules:
            return name
    return None


def _from_module(
    node: ast.ImportFrom, package: str, module: str, is_package: bool
) -> list[str]:
    """Name in full the module that a ``from ... import`` imports from."""
    named = node.module.split(".") if node.module else []
    if not node.level:
        return named
    here = [package, *module.split(".")]
    if not is_package:
        here = here[:-1]
    return [*here[: len(here) - (node.level - 1)], *named]


def _imports_of(
    source: str, package: str, module: str, modules: set[str], is_package: bool
) -> set[str]:
    """List the modules of its own package that a module imports, anywhere in it."""
    named: list[list[str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            named += [alias.name.split(".") for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = _from_module(node, package, module, is_package)
            named += [[*base, alias.name] for alias in node.names]
    found = {_resolve(parts[1:], modules) for parts in named if parts[0] == package}
    return {name for name in found if name is not None and name != module}


def _graph_of(package: str) -> dict[str, set[str]]:
    """Map each of a package's modules to the modules of the package it imports."""
    modules = _modules_of(package)
    return {
        name: _imports_of(
            path.read_text(),
            package,
            name,
            set(modules),
            is_package=path.name == "__init__.py",
        )
        for name, path in modules.items()
    }


def _violations(layers: list[set[str]], graph: dict[str, set[str]]) -> list[str]:
    """Say what breaks the layers, in plain words."""
    layer_of = {name: depth for depth, layer in enumerate(layers) for name in layer}
    found = [
        f"{name} has a layer but isn't a module"
        for name in sorted(set(layer_of) - set(graph))
    ]
    for name, imported in sorted(graph.items()):
        if name not in layer_of:
            found.append(f"{name} has no layer")
            continue
        for target in sorted(imported):
            if target in layer_of and layer_of[target] <= layer_of[name]:
                found.append(f"{name} imports {target}, which isn't in a lower layer")
    return found


@pytest.mark.parametrize("package", sorted(LAYERS))
def test_each_module_imports_only_from_the_layers_below(package):
    assert _violations(LAYERS[package], _graph_of(package)) == []


LAYERED = [{"top"}, {"middle", "beside"}, {"bottom"}]


def test_an_import_from_the_same_layer_breaks_the_layers():
    graph = {"top": set(), "middle": {"beside"}, "beside": set(), "bottom": set()}
    assert _violations(LAYERED, graph) == [
        "middle imports beside, which isn't in a lower layer"
    ]


def test_an_import_from_a_higher_layer_breaks_the_layers():
    graph = {"top": {"middle"}, "middle": set(), "beside": set(), "bottom": {"top"}}
    assert _violations(LAYERED, graph) == [
        "bottom imports top, which isn't in a lower layer"
    ]


def test_a_module_needs_a_layer_and_a_layer_needs_its_modules():
    graph = {"top": set(), "middle": set(), "bottom": set(), "new": {"bottom"}}
    assert _violations(LAYERED, graph) == [
        "beside has a layer but isn't a module",
        "new has no layer",
    ]


def test_every_kind_of_import_is_found():
    source = """
from typing import TYPE_CHECKING

import backend.db
from backend import claims
from backend.routes import Db, records
from . import errors
from .schemas import ClaimStatus

if TYPE_CHECKING:
    from backend.logs import RequestRecord


def later():
    import backend.runs
"""
    modules = {
        "db",
        "claims",
        "routes",
        "routes.records",
        "errors",
        "schemas",
        "logs",
        "runs",
        "main",
    }
    assert _imports_of(source, "backend", "main", modules, is_package=False) == {
        "db",
        "claims",
        "routes",
        "routes.records",
        "errors",
        "schemas",
        "logs",
        "runs",
    }
