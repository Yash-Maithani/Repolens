"""Java imports: what they point to, and how they are classified (SPEC.md section 7b)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import write_files
from repolens.java.analyzer import analyze
from repolens.java.jdk_packages import JDK_PACKAGES
from repolens.model import Evidence, ImportClass

LOCAL = ImportClass.LOCAL
STDLIB = ImportClass.STDLIB
EXTERNAL = ImportClass.EXTERNAL
UNRESOLVED = ImportClass.UNRESOLVED

PROJECT = {
    "com/shop/order/Order.java": (
        "package com.shop.order;\n"
        "public class Order { public static class Line {} }\n"
        "class Helper {}\n"  # a second top-level class in the same file
    ),
    "com/shop/util/Money.java": "package com.shop.util;\npublic class Money {}\n",
}


def imports_of(tmp_path: Path, *statements: str) -> list[tuple[str, ImportClass]]:
    """Targets of the given import statements, written in com/shop/app/Main.java."""
    source = "package com.shop.app;\n" + "\n".join(statements) + "\nclass Main {}\n"
    write_files(tmp_path, {**PROJECT, "com/shop/app/Main.java": source})
    result = analyze(tmp_path)
    assert result.errors == []
    return sorted(
        ((e.target, e.classification) for e in result.edges if e.source == "com.shop.app.Main"),
        key=lambda pair: pair[0],
    )


@pytest.mark.parametrize(
    ("statement", "target", "classification"),
    [
        ("import com.shop.order.Order;", "com.shop.order.Order", LOCAL),
        ("import com.shop.order.Order.Line;", "com.shop.order.Order", LOCAL),
        ("import com.shop.order.Order.*;", "com.shop.order.Order", LOCAL),
        ("import com.shop.order.Helper;", "com.shop.order.Order", LOCAL),
        ("import static com.shop.util.Money.round;", "com.shop.util.Money", LOCAL),
        ("import static com.shop.util.Money.*;", "com.shop.util.Money", LOCAL),
        ("import com.shop.order.Missing;", "com.shop.order.Missing", UNRESOLVED),
        ("import com.shop.order.Missing.Inner;", "com.shop.order.Missing.Inner", UNRESOLVED),
        ("import static com.shop.order.Missing.x;", "com.shop.order.Missing", UNRESOLVED),
        ("import java.util.List;", "java.util.List", STDLIB),
        ("import java.util.Map.Entry;", "java.util.Map.Entry", STDLIB),
        ("import java.util.*;", "java.util", STDLIB),
        ("import static java.lang.Math.max;", "java.lang.Math", STDLIB),
        ("import javax.xml.bind.JAXBContext;", "javax.xml.bind.JAXBContext", STDLIB),
        ("import org.slf4j.Logger;", "org.slf4j.Logger", EXTERNAL),
        ("import org.slf4j.*;", "org.slf4j", EXTERNAL),
        ("import javax.servlet.http.HttpServlet;", "javax.servlet.http.HttpServlet", EXTERNAL),
        # The same company prefix, but a package that is not in this repository.
        ("import com.shop.client.Api;", "com.shop.client.Api", EXTERNAL),
    ],
)
def test_import_target_and_class(
    tmp_path: Path, statement: str, target: str, classification: ImportClass
) -> None:
    assert imports_of(tmp_path, statement) == [(target, classification)]


def test_evidence_is_the_whole_statement_on_one_line(tmp_path: Path) -> None:
    write_files(tmp_path, {"A.java": "\r\nimport\r\n    java.util.List;\r\nclass A {}\r\n"})
    [edge] = analyze(tmp_path).edges
    assert edge.evidence == Evidence("A.java", 2, "import java.util.List;")


def test_import_of_the_files_own_class_is_not_an_edge(tmp_path: Path) -> None:
    source = "package com.shop;\nimport com.shop.A.Inner;\nclass A { static class Inner {} }\n"
    write_files(tmp_path, {"com/shop/A.java": source})
    assert analyze(tmp_path).edges == []


def test_broken_file_gives_no_edges_but_can_be_imported(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "a/Broken.java": "package a;\nimport java.util.List;\nclass Broken { int = ; }\n",
            "b/User.java": "package b;\nimport a.Broken;\nclass User {}\n",
        },
    )
    [edge] = analyze(tmp_path).edges
    assert (edge.source, edge.target, edge.classification) == ("b.User", "a.Broken", LOCAL)


def test_jdk_list_has_jdk_packages_and_nothing_else() -> None:
    # One package per source version: 8 (removed later), 11, 17, 21, 25.
    for package in ["org.omg.CORBA", "java.net.http", "java.util.random", "java.lang", "java.lang.classfile"]:
        assert package in JDK_PACKAGES
    for package in ["javax.servlet", "javax.persistence", "javax.inject", "jakarta.servlet", "jdk"]:
        assert package not in JDK_PACKAGES
    assert not [package for package in JDK_PACKAGES if ".internal" in package]
