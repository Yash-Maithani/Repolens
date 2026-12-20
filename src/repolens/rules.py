"""Check the architecture rules of repolens.yml (SPEC.md section 7c).

Only resolved dependencies count (graph.counted_edges): an edge must point
into the repository and come from an import or a same-package use. Dynamic
imports never break a rule.
"""

from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatchcase

from repolens.config import Config, ConfigError, Layer
from repolens.graph import counted_edges
from repolens.model import Edge, LayerViolation, Module


def matches(module_id: str, pattern: str) -> bool:
    """Match a module id against one pattern, with the same wildcards as --exclude.

    "app.service.*" also matches "app.service" itself. That is the id of
    app/service/__init__.py, which clearly belongs to the same layer and
    would otherwise be missed without any notice.
    """
    if fnmatchcase(module_id, pattern):
        return True
    return pattern.endswith(".*") and fnmatchcase(module_id, pattern[: -len(".*")])


def assign_layers(modules: Iterable[Module], layers: Iterable[Layer]) -> dict[str, Layer]:
    """Return {module id: its layer}. Modules in no layer are left out.

    A module in two layers is a ConfigError: picking one of them silently
    could hide a violation.
    """
    layers = list(layers)
    assigned: dict[str, Layer] = {}
    for module in modules:
        found = [
            layer for layer in layers if any(matches(module.id, p) for p in layer.modules)
        ]
        if len(found) > 1:
            names = " and ".join(f"'{layer.name}'" for layer in found)
            raise ConfigError(f"module {module.id} is in more than one layer: {names}")
        if found:
            assigned[module.id] = found[0]
    return assigned


def check_layers(
    config: Config, modules: Iterable[Module], edges: Iterable[Edge]
) -> list[LayerViolation]:
    """Return one violation for every edge into a layer that the source may not use."""
    layer_of = assign_layers(modules, config.layers)
    violations: list[LayerViolation] = []
    for edge in counted_edges(edges):
        source = layer_of.get(edge.source)
        target = layer_of.get(edge.target)
        if source is None or target is None:
            continue  # a module in no layer is not checked
        if target.name != source.name and target.name not in source.may_use:
            violations.append(LayerViolation(edge, source.name, target.name))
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
