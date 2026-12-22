"""Classes written with their full name, without an import (SPEC.md section 7b)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from helpers import write_files
from repolens import cli
from repolens.java.analyzer import analyze
from repolens.model import Edge, EdgeKind, Evidence, ImportClass

QUALIFIED = EdgeKind.QUALIFIED
ORDER = {"shop/Order.java": "package shop;\npublic class Order {}\n"}


def edges_of(tmp_path: Path, files: dict[str, str]) -> list[Edge]:
    """The edges of app.Main that stay inside the project."""
    write_files(tmp_path, files)
    result = analyze(tmp_path)
    assert result.errors == []
    local = [e for e in result.edges if e.classification is ImportClass.LOCAL]
    return sorted((e for e in local if e.source == "app.Main"), key=lambda e: e.target)


def main_with(body: str, before: str = "") -> dict[str, str]:
    return {"app/Main.java": f"package app;\n{before}class Main {{\n  {body}\n}}\n"}


@pytest.mark.parametrize(
    "body",
    [
        "shop.Order field;",
        "shop.Order make() { return null; }",
        "void m(shop.Order... orders) {}",
        "Object o = new shop.Order();",
        "Object o = new shop.Order[3];",
        "java.util.List<shop.Order> orders;",
        "java.util.Map<String, ? extends shop.Order> orders;",
        "<T extends shop.Order> void m(T t) {}",
        "class Inner extends shop.Order {}",
        "class Inner implements shop.Order {}",
        "interface Inner extends shop.Order {}",
        "void m() throws shop.Order {}",
        "void m() { try { } catch (shop.Order e) { } }",
        "@shop.Order void m() {}",
        "@shop.Order(1) void m() {}",
        "@Deprecated(since = shop.Order.V) void m() {}",
        "Object o = (shop.Order) null;",
        "boolean m(Object o) { return o instanceof shop.Order; }",
        "Object o = shop.Order.class;",
        "Runnable r = shop.Order::new;",
        "Runnable r = shop.Order::run;",
        "Runnable r = shop.Order<String>::new;",
        "Object o = shop.Order.create();",
        "Object o = shop.Order.create().next().last;",
        "int max = shop.Order.MAX;",
        "int max = shop.Order.ALL[0].size();",
        "void m() { shop.Order.count = 1; }",
        "int m(int x) { switch (x) { case shop.Order.A: return 1; } return 0; }",
        # A nested class belongs to the file of its outer class.
        "shop.Order.Line line;",
        "shop.Order<String>.Line line;",
        "Object l = shop.Order.Line.create();",
        "shop.@Deprecated Order field;",
        "shop /* Order */ . Order field;",
    ],
)
def test_every_way_to_write_a_full_name_is_found(tmp_path: Path, body: str) -> None:
    text = " ".join(body.split())
    assert edges_of(tmp_path, main_with(body) | ORDER) == [
        Edge("app.Main", "shop.Order", QUALIFIED, ImportClass.LOCAL, Evidence("app/Main.java", 3, text))
    ]


@pytest.mark.parametrize(
    "body",
    [
        "// shop.Order\n /* shop.Order */ /** {@link shop.Order} */ int x;",
        'String s = "shop.Order";',
        "shop.Missing field;",  # not a class of this project
        "other.shop.Order field;",  # another package that ends the same way
        "Object o = this.shop.Order;",  # a field
        "Object o = shop().Order;",  # the result of a method
        "Object o = shop.run();",  # shop is not a class
    ],
)
def test_names_that_are_not_the_class_give_no_edge(tmp_path: Path, body: str) -> None:
    assert edges_of(tmp_path, main_with(body) | ORDER) == []


@pytest.mark.parametrize(
    "body",
    [
        "Shop shop; int x = shop.Order.MAX;",
        "int m(Shop shop) { return shop.Order.MAX; }",
        "void m(Shop... shop) { shop.Order.run(); }",
        "void m() { Shop shop = null; shop.Order.run(); }",
        "void m() { for (Shop shop : all) shop.Order.run(); }",
        "void m() { try (Shop shop = open()) { shop.Order.run(); } }",
        "void m() { try { } catch (Shop shop) { shop.Order.run(); } }",
        "F f = shop -> shop.Order.MAX;",
        "F f = (a, shop) -> shop.Order.MAX;",
        "boolean m(Object o) { return o instanceof Shop shop && shop.Order.OK; }",
        "int m(Object o) { return switch (o) { case Shop shop -> shop.Order.MAX; default -> 0; }; }",
        "int m(Object o) { return switch (o) { case R(var shop) -> shop.Order.MAX; default -> 0; }; }",
        "record R(Shop shop) { int m() { return shop.Order.MAX; } }",
        "enum E { shop; int m() { return shop.Order.MAX; } }",
        "Shop shop; Runnable r = shop.Order::run;",
    ],
)
def test_a_variable_is_not_a_package(tmp_path: Path, body: str) -> None:
    assert edges_of(tmp_path, main_with(body) | ORDER) == []


def test_a_type_is_never_a_variable(tmp_path: Path) -> None:
    # In front of a type name, Java only looks for packages and classes. A
    # field that happens to be called "shop" must not hide the dependency.
    [edge] = edges_of(tmp_path, main_with("String shop; shop.Order order;") | ORDER)
    assert (edge.target, edge.kind) == ("shop.Order", QUALIFIED)


@pytest.mark.parametrize("line", ["import shop.Order;\n", "import shop.*;\n", "import static shop.Order.MAX;\n"])
def test_no_second_edge_next_to_an_import(tmp_path: Path, line: str) -> None:
    files = main_with("Order a; shop.Order b;", before=line) | ORDER
    assert [e.kind for e in edges_of(tmp_path, files)] == [EdgeKind.IMPORT]


def test_no_second_edge_next_to_a_same_package_use(tmp_path: Path) -> None:
    files = main_with("app.Order a; Order b;") | {"app/Order.java": "package app;\nclass Order {}\n"}
    assert [e.kind for e in edges_of(tmp_path, files)] == [EdgeKind.SAME_PACKAGE]


def test_a_full_name_in_the_same_package_counts(tmp_path: Path) -> None:
    files = main_with("app.Order a;") | {"app/Order.java": "package app;\nclass Order {}\n"}
    assert [e.kind for e in edges_of(tmp_path, files)] == [QUALIFIED]


def test_one_edge_with_the_first_line_as_evidence(tmp_path: Path) -> None:
    files = main_with("Object a = shop.Order.A;\n  shop.Order b;\n  shop.Order.Line c;") | ORDER
    [edge] = edges_of(tmp_path, files)
    assert edge.evidence == Evidence("app/Main.java", 3, "Object a = shop.Order.A;")


def test_no_edge_from_a_file_to_itself(tmp_path: Path) -> None:
    assert edges_of(tmp_path, main_with("app.Main other; Object o = app.Main.this;")) == []


def test_a_second_class_of_a_file_gives_an_edge_to_the_file(tmp_path: Path) -> None:
    files = main_with("shop.Helper h;") | {
        "shop/Order.java": "package shop;\nclass Order {}\nclass Helper {}\n"
    }
    assert [e.target for e in edges_of(tmp_path, files)] == ["shop.Order"]


def test_a_cycle_through_full_names(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "a/One.java": "package a;\npublic class One { b.Two two; }\n",
            "b/Two.java": "package b;\npublic class Two { a.One one; }\n",
        },
    )
    [cycle] = analyze(tmp_path).cycles
    assert cycle.modules == ("a.One", "b.Two")
    assert {edge.kind for edge in cycle.edges} == {QUALIFIED}


LAYERS = {
    "repolens.yml": (
        "version: 1\n"
        "layers:\n"
        '  web: {modules: ["web.*"]}\n'
        '  data: {modules: ["data.*"]}\n'
    ),
    "web/Page.java": "package web;\nclass Page {\n  data.Store store;\n}\n",
    "data/Store.java": "package data;\npublic class Store {}\n",
}


def test_check_fails_on_a_full_name_and_the_baseline_accepts_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, LAYERS)
    assert cli.main(["check", str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "web/Page.java:3: layers: web.Page (web) -> data.Store (data) [qualified]\n"
        "1 new violation.\n"
    )
    assert cli.main(["baseline", "update", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "repolens-baseline.json").read_bytes())
    assert data["fingerprints"] == [
        {"kind": "qualified", "rule": "layers", "source": "web.Page", "target": "data.Store"}
    ]
    capsys.readouterr()
    assert cli.main(["check", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "No new violations, 1 known from the baseline.\n"


def test_the_map_draws_a_full_name_as_an_arrow(tmp_path: Path) -> None:
    write_files(tmp_path, LAYERS)
    page = tmp_path / "report.html"
    assert cli.main(["report", str(tmp_path), "-o", str(page)]) == 0
    text = page.read_text(encoding="utf-8")
    data = json.loads(text.split('id="report-data">')[1].split("</script>")[0])
    [arrow] = data["map"]["edges"]
    assert arrow["violation"] is True
    assert "[qualified]" in text
