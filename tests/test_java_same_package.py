"""Classes used without an import of their own: same package and wildcard imports."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import write_files
from repolens.java.analyzer import analyze
from repolens.model import Edge, EdgeKind, Evidence, ImportClass

SAME = EdgeKind.SAME_PACKAGE
IMPORT = EdgeKind.IMPORT


def edges_of(tmp_path: Path, files: dict[str, str], source: str = "shop.Main") -> list[Edge]:
    write_files(tmp_path, files)
    result = analyze(tmp_path)
    assert result.errors == []
    return sorted((e for e in result.edges if e.source == source), key=lambda e: e.target)


def targets(edges: list[Edge]) -> list[tuple[str, EdgeKind]]:
    return [(edge.target, edge.kind) for edge in edges]


@pytest.mark.parametrize(
    "body",
    [
        "Order field;",
        "Order make() { return null; }",
        "void m(java.util.List<Order> orders) {}",
        "Object o = new Order();",
        "Object o = new Order[3];",
        "Object o = (Order) null;",
        "Object o = Order.class;",
        "Object o = Order.create();",
        "int max = Order.MAX;",
        "Runnable r = Order::new;",
        "Order.Line line;",
        "Object l = Order.Line.create();",
        "void m() throws Order {}",
        "void m() { try { } catch (Order e) { } }",
        "boolean m(Object o) { return o instanceof Order; }",
        "boolean m(Object o) { return o instanceof Order(var id); }",
        "@Order void m() {}",
        "@Order(1) void m() {}",
        "class Inner extends Order {}",
        "<T extends Order> void m(T t) {}",
    ],
)
def test_every_way_to_use_a_class_is_found(tmp_path: Path, body: str) -> None:
    files = {
        "shop/Main.java": "package shop;\nclass Main {\n  " + body + "\n}\n",
        "shop/Order.java": "package shop;\nclass Order {}\n",
    }
    assert edges_of(tmp_path, files) == [
        Edge("shop.Main", "shop.Order", SAME, ImportClass.LOCAL, Evidence("shop/Main.java", 3, body))
    ]


@pytest.mark.parametrize(
    "body",
    [
        "// Order\n /* Order */ /** {@link Order} */ int x;",
        'String s = "Order";',
        "int order; int x = order;",
        "other.Order field;",  # another package, written in full
        "java.util.Map.Order field;",  # a class inside another class
        "class Order {} Order field;",  # this file has its own Order
        "<Order> void m(Order x) {}",  # Order is a type parameter here
    ],
)
def test_names_that_are_not_the_class_give_no_edge(tmp_path: Path, body: str) -> None:
    files = {
        "shop/Main.java": "package shop;\nclass Main {\n  " + body + "\n}\n",
        "shop/Order.java": "package shop;\nclass Order {}\n",
    }
    assert edges_of(tmp_path, files) == []


def test_only_the_first_line_is_evidence(tmp_path: Path) -> None:
    files = {
        "shop/Main.java": "package shop;\nclass Main {\n  Order a;\n  Order b;\n}\n",
        "shop/Order.java": "package shop;\nclass Order {}\n",
    }
    [edge] = edges_of(tmp_path, files)
    assert edge.evidence == Evidence("shop/Main.java", 3, "Order a;")


def test_two_classes_of_one_file_give_one_edge(tmp_path: Path) -> None:
    files = {
        "shop/Main.java": "package shop;\nclass Main {\n  Helper h;\n  Order o;\n}\n",
        "shop/Order.java": "package shop;\nclass Order {}\nclass Helper {}\n",
    }
    [edge] = edges_of(tmp_path, files)
    assert edge.target == "shop.Order"
    assert edge.evidence.line == 3


def test_same_class_name_in_another_package_is_not_same_package(tmp_path: Path) -> None:
    files = {
        "shop/Main.java": "package shop;\nclass Main { Order o; }\n",
        "other/Order.java": "package other;\nclass Order {}\n",
    }
    assert edges_of(tmp_path, files) == []


def test_default_package_classes_see_each_other(tmp_path: Path) -> None:
    files = {"Main.java": "class Main { Order o; }", "Order.java": "class Order {}"}
    assert targets(edges_of(tmp_path, files, source="Main")) == [("Order", SAME)]


def test_import_by_name_wins_over_the_same_package(tmp_path: Path) -> None:
    files = {
        "shop/Main.java": "package shop;\nimport other.Order;\nclass Main { Order o; }\n",
        "shop/Order.java": "package shop;\nclass Order {}\n",
        "other/Order.java": "package other;\npublic class Order {}\n",
    }
    assert targets(edges_of(tmp_path, files)) == [("other.Order", IMPORT)]


WILDCARD = {
    "shop/Main.java": "package shop;\nimport model.*;\nclass Main { User u; }\n",
    "model/User.java": "package model;\npublic class User {}\n",
    "model/Unused.java": "package model;\npublic class Unused {}\n",
}


def test_wildcard_import_gives_edges_only_to_used_classes(tmp_path: Path) -> None:
    [edge] = edges_of(tmp_path, WILDCARD)
    assert (edge.target, edge.kind) == ("model.User", IMPORT)
    assert edge.evidence == Evidence("shop/Main.java", 2, "import model.*;")


def test_same_package_wins_over_a_wildcard_import(tmp_path: Path) -> None:
    files = {**WILDCARD, "shop/User.java": "package shop;\nclass User {}\n"}
    assert targets(edges_of(tmp_path, files)) == [("shop.User", SAME)]


def test_classes_that_use_each_other_are_a_cycle(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "shop/Order.java": "package shop;\nclass Order { Line line; }\n",
            "shop/Line.java": "package shop;\nclass Line { Order order; }\n",
        },
    )
    [cycle] = analyze(tmp_path).cycles
    assert cycle.modules == ("shop.Line", "shop.Order")
    assert {edge.kind for edge in cycle.edges} == {SAME}
