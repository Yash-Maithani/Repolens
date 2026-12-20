"""Check the architecture rules of repolens.yml (SPEC.md section 7c).

Only resolved dependencies count (graph.counted_edges): an edge must point
into the repository and come from an import or a same-package use. Dynamic
imports never break a rule.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from fnmatch import fnmatchcase

from repolens.config import Config, ConfigError, Layer
from repolens.graph import (
    build_graph,
    counted_edges,
    find_cycles,
    strongly_connected_components,
)
from repolens.model import CycleViolation, Edge, LayerViolation, Module, edge_sort_key


def matches(module_id: str, pattern: str) -> bool:
    """Match a module id against one pattern, with the same wildcards as --exclude.

    "app.service.*" also matches "app.service" itself. That is the id of
    app/service/__init__.py, which clearly belongs to the same layer and
    would otherwise be missed without any notice.
    """
    if fnmatchcase(module_id, pattern):
        return True
    return pattern.endswith(".*") and fnmatchcase(module_id, pattern[: -len(".*")])


def assign_layers(ids: Iterable[str], layers: Iterable[Layer]) -> dict[str, Layer]:
    """Return {module id: its layer}. Modules in no layer are left out.

    A module in two layers is a ConfigError: picking one of them silently
    could hide a violation.
    """
    layers = list(layers)
    assigned: dict[str, Layer] = {}
    for module_id in ids:
        found = [
            layer for layer in layers if any(matches(module_id, p) for p in layer.modules)
        ]
        if len(found) > 1:
            names = " and ".join(f"'{layer.name}'" for layer in found)
            raise ConfigError(f"module {module_id} is in more than one layer: {names}")
        if found:
            assigned[module_id] = found[0]
    return assigned


def check_layers(
    config: Config, modules: Iterable[Module], edges: Iterable[Edge]
) -> list[LayerViolation]:
    """Return one violation for every edge into a layer that the source may not use."""
    counted = counted_edges(edges)
    # A Python folder without __init__.py can be a target but is not a module,
    # so the targets are added to the module ids.
    ids = {module.id for module in modules} | {edge.target for edge in counted}
    layer_of = assign_layers(sorted(ids), config.layers)
    violations: list[LayerViolation] = []
    for edge in counted:
        source = layer_of.get(edge.source)
        target = layer_of.get(edge.target)
        if source is None or target is None:
            continue  # a module in no layer is not checked
        if target.name != source.name and target.name not in source.may_use:
            violations.append(LayerViolation(edge, source.name, target.name))
    return violations


def package_of(module: Module) -> str:
    """Return the package a module is in. "." is the top, where there is no package.

    app/core/db.py         (id "app.core.db") -> "app.core"
    app/core/__init__.py   (id "app.core")    -> "app.core", it IS the package
    main.py                (id "main")        -> "."
    """
    if module.path.endswith("/__init__.py"):
        return module.id
    return module.id.rpartition(".")[0] or "."


def check_cycles(
    config: Config, modules: Iterable[Module], edges: Iterable[Edge]
) -> list[CycleViolation]:
    """Return one violation per loop, between modules or between packages."""
    if config.no_cycles == "off":
        return []
    if config.no_cycles == "modules":
        return [CycleViolation("modules", c.modules, c.edges) for c in find_cycles(edges)]

    # Packages: draw the same graph again with one node per package. Edges
    # inside one package disappear, so only loops BETWEEN packages are left.
    counted = counted_edges(edges)
    # A target that is not a module is a Python folder without __init__.py:
    # it is a package itself. Real modules then replace these entries.
    package = {edge.target: edge.target for edge in counted}
    package.update({module.id: package_of(module) for module in modules})
    crossing = [edge for edge in counted if package[edge.source] != package[edge.target]]
    graph = build_graph(
        replace(edge, source=package[edge.source], target=package[edge.target])
        for edge in crossing
    )
    violations: list[CycleViolation] = []
    for component in strongly_connected_components(graph):
        if len(component) > 1:
            members = set(component)
            inside = [
                edge
                for edge in crossing
                if package[edge.source] in members and package[edge.target] in members
            ]
            violations.append(
                CycleViolation(
                    "packages", tuple(sorted(members)), tuple(sorted(inside, key=edge_sort_key))
                )
            )
    return violations


def unmatched_patterns(config: Config, modules: Iterable[Module]) -> list[tuple[str, str]]:
    """Return every (layer name, pattern) that matches no module: often a typo."""
    ids = [module.id for module in modules]
    return [
        (layer.name, pattern)
        for layer in config.layers
        for pattern in layer.modules
        if not any(matches(module_id, pattern) for module_id in ids)
    ]
