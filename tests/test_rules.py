"""Architecture rules (SPEC.md section 7c)."""

from __future__ import annotations

import pytest

from repolens.config import ConfigError, parse_config
from repolens.model import Edge, EdgeKind, Evidence, ImportClass, Module
from repolens.rules import check_layers, matches, unmatched_patterns

CONFIG = parse_config(
    """
version: 1
layers:
  controller: {modules: ["app.controller.*"], may_use: [service]}
  service: {modules: ["app.service.*"], may_use: [repository]}
  repository: {modules: ["app.repository.*"]}
"""
)


def module(module_id: str) -> Module:
    return Module(module_id, "python", module_id.replace(".", "/") + ".py")


def edge(
    source: str,
    target: str,
    kind: EdgeKind = EdgeKind.IMPORT,
    classification: ImportClass = ImportClass.LOCAL,
) -> Edge:
    path = source.replace(".", "/") + ".py"
    return Edge(source, target, kind, classification, Evidence(path, 1, "import"))


def broken(*edges: Edge) -> list[tuple[str, str]]:
    """(source layer, target layer) of every violation."""
    modules = [module(i) for i in sorted({i for e in edges for i in (e.source, e.target)})]
    return [(v.source_layer, v.target_layer) for v in check_layers(CONFIG, modules, edges)]


@pytest.mark.parametrize(
    ("module_id", "pattern", "expected"),
    [
        ("app.service", "app.service", True),
        ("app.service.x", "app.service", False),
        ("app.service.x.y", "app.service.*", True),
        ("app.service", "app.service.*", True),  # the package's own __init__.py
        ("app.services", "app.service.*", False),
        ("shop.order.controller.A", "*.controller.*", True),
        ("App.service.x", "app.service.*", False),  # case-sensitive everywhere
    ],
)
def test_patterns(module_id: str, pattern: str, expected: bool) -> None:
    assert matches(module_id, pattern) is expected


def test_allowed_dependencies_are_fine() -> None:
    assert broken(
        edge("app.controller.a", "app.service.a"),
        edge("app.service.a", "app.repository.a"),
        edge("app.service.a", "app.service.b"),  # the same layer
    ) == []


def test_skipping_a_layer_is_a_violation() -> None:
    assert broken(edge("app.controller.a", "app.repository.a")) == [("controller", "repository")]


def test_going_back_up_is_a_violation() -> None:
    assert broken(edge("app.repository.a", "app.service.a")) == [("repository", "service")]


def test_same_package_edges_count() -> None:
    bad = edge("app.controller.a", "app.repository.a", EdgeKind.SAME_PACKAGE)
    assert broken(bad) == [("controller", "repository")]


def test_dynamic_and_not_resolved_edges_never_break_a_rule() -> None:
    assert broken(
        edge("app.controller.a", "app.repository.a", EdgeKind.DYNAMIC),
        edge("app.controller.a", "app.repository.b", classification=ImportClass.UNRESOLVED),
    ) == []


def test_modules_in_no_layer_are_not_checked() -> None:
    assert broken(
        edge("main", "app.repository.a"), edge("app.repository.a", "main")
    ) == []


def test_module_in_two_layers_is_an_error() -> None:
    config = parse_config("version: 1\nlayers: {a: {modules: ['x.*']}, b: {modules: ['*.y']}}")
    with pytest.raises(ConfigError, match="x.y is in more than one layer: 'a' and 'b'"):
        check_layers(config, [module("x.y")], [])


def test_patterns_that_match_nothing_are_reported() -> None:
    modules = [module("app.service.a"), module("app.controller")]
    assert unmatched_patterns(CONFIG, modules) == [("repository", "app.repository.*")]
