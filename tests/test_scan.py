"""Whole repository: Python and Java together, through the CLI (SPEC.md section 10c)."""

from __future__ import annotations

import json
from pathlib import Path

from helpers import FIXTURES, write_files
from repolens import cli
from repolens.output import to_json
from repolens.scan import scan

PROJECT = FIXTURES / "java_project"
EXPECTED = FIXTURES / "expected" / "java_project.json"


def test_java_project_end_to_end(tmp_path: Path) -> None:
    target = tmp_path / "graph.json"
    assert cli.main(["scan", str(PROJECT), "-o", str(target)]) == 0
    assert target.read_bytes() == EXPECTED.read_bytes()


def test_scanning_twice_is_byte_identical() -> None:
    assert to_json(scan(PROJECT)) == to_json(scan(PROJECT))


def test_java_project_facts() -> None:
    # The same facts as in the expected file, in a form that is easy to read.
    data = json.loads(to_json(scan(PROJECT)))
    edges = {(e["source"], e["target"]): (e["kind"], e["classification"]) for e in data["edges"]}
    assert edges == {
        ("com.shop.app.OrderController", "com.shop.model.User"): ("import", "local"),
        ("com.shop.app.OrderController", "com.shop.order.Missing"): ("import", "unresolved"),
        ("com.shop.app.OrderController", "com.shop.order.Order"): ("import", "local"),
        ("com.shop.app.OrderController", "org.slf4j.Logger"): ("import", "external"),
        ("com.shop.order.Order", "com.shop.order.OrderLine"): ("same_package", "local"),
        ("com.shop.order.Order", "java.util.List"): ("import", "stdlib"),
        ("com.shop.order.OrderLine", "com.shop.order.Order"): ("same_package", "local"),
        ("scripts.report", "os"): ("import", "stdlib"),
    }
    assert [c["modules"] for c in data["cycles"]] == [
        ["com.shop.order.Order", "com.shop.order.OrderLine"]
    ]
    assert data["language_roots"] == {"java": ["src/main/java"], "python": ["."]}
    assert data["errors"] == [
        {"file": "src/main/java/com/shop/app/Broken.java", "line": 4, "type": "SyntaxError"}
    ]
    assert data["schema_version"] == 3


def test_a_language_without_files_is_not_listed(tmp_path: Path) -> None:
    assert scan(tmp_path).language_roots == {}
    write_files(tmp_path, {"A.java": "class A {}"})
    assert scan(tmp_path).language_roots == {"java": ["."]}


def test_exclude_works_for_both_languages_with_an_iterator() -> None:
    result = scan(PROJECT, exclude=iter(["scripts/*", "*/app/*"]))
    assert sorted(module.id for module in result.modules) == [
        "com.shop.model.Unused",
        "com.shop.model.User",
        "com.shop.order.Order",
        "com.shop.order.OrderLine",
    ]


def test_same_ids_in_two_languages_never_make_a_cycle(tmp_path: Path) -> None:
    # Python: a -> b. Java: b -> a. Mixed up, this would look like a loop.
    write_files(
        tmp_path,
        {
            "a.py": "import b\n",
            "b.py": "",
            "a.java": "class a {}",
            "b.java": "class b { a field; }",
        },
    )
    result = scan(tmp_path)
    assert {(e.source, e.target) for e in result.edges} == {("a", "b"), ("b", "a")}
    assert result.cycles == []
