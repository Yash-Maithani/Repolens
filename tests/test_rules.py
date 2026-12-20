"""Architecture rules (SPEC.md section 7c)."""

from __future__ import annotations

import pytest

from repolens.config import Config, ConfigError, parse_config
from repolens.model import Edge, EdgeKind, Evidence, ImportClass, Module
from repolens.rules import check_cycles, check_layers, matches, package_of, unmatched_patterns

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


def test_folder_without_init_is_checked_too() -> None:
    # `import app.repository` where app/repository/ has no __init__.py: the
    # target is local, but it is not in the list of modules.
    bad = edge("app.controller.a", "app.repository")
    [violation] = check_layers(CONFIG, [module("app.controller.a")], [bad])
    assert violation.target_layer == "repository"


def test_package_of() -> None:
    assert package_of(Module("app.core.db", "python", "app/core/db.py")) == "app.core"
    assert package_of(Module("app.core", "python", "app/core/__init__.py")) == "app.core"
    assert package_of(Module("main", "python", "main.py")) == "."
    assert package_of(Module("__init__", "python", "__init__.py")) == "."
    assert package_of(Module("com.shop.Order", "java", "src/com/shop/Order.java")) == "com.shop"


def cycles(level: str, *edges: Edge) -> list[tuple[str, ...]]:
    modules = [module(i) for i in sorted({i for e in edges for i in (e.source, e.target)})]
    return [v.members for v in check_cycles(Config(no_cycles=level), modules, edges)]


LOOP_IN_ONE_PACKAGE = (edge("a.x", "a.y"), edge("a.y", "a.x"))
# No loop between modules: a.x -> b.x and b.y -> a.y. But a and b need each other.
LOOP_BETWEEN_PACKAGES = (edge("a.x", "b.x"), edge("b.y", "a.y"))


def test_no_cycles_modules() -> None:
    assert cycles("modules", *LOOP_IN_ONE_PACKAGE) == [("a.x", "a.y")]
    assert cycles("modules", *LOOP_BETWEEN_PACKAGES) == []


def test_no_cycles_packages() -> None:
    assert cycles("packages", *LOOP_IN_ONE_PACKAGE) == []
    assert cycles("packages", *LOOP_BETWEEN_PACKAGES) == [("a", "b")]


def test_no_cycles_off() -> None:
    assert cycles("off", *LOOP_IN_ONE_PACKAGE, *LOOP_BETWEEN_PACKAGES) == []


def test_package_loop_lists_only_the_edges_between_its_packages() -> None:
    inside, outside = edge("a.x", "a.y"), edge("a.x", "c.x")
    edges = [*LOOP_BETWEEN_PACKAGES, inside, outside]
    modules = [module(i) for i in ["a.x", "a.y", "b.x", "b.y", "c.x"]]
    [violation] = check_cycles(Config(no_cycles="packages"), modules, edges)
    assert violation.edges == LOOP_BETWEEN_PACKAGES


def test_dynamic_edges_never_make_a_package_loop() -> None:
    assert cycles("packages", edge("a.x", "b.x"), edge("b.y", "a.y", EdgeKind.DYNAMIC)) == []


def test_folder_without_init_is_a_package() -> None:
    edges = [edge("main", "ns"), edge("ns.a", "main")]
    modules = [module("main"), module("ns.a")]
    [violation] = check_cycles(Config(no_cycles="packages"), modules, edges)
    assert violation.members == (".", "ns")
