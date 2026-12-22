"""Java parser: the pinned grammar loads, and syntax errors are found (D52)."""

from __future__ import annotations

from repolens.java.parser import first_error_line, parse


def error_line(source: str) -> int | None:
    return first_error_line(parse(source.encode("utf-8")).root_node)


def test_valid_java_has_no_error() -> None:
    root = parse(b"package com.shop;\n\nclass Order {}\n").root_node
    assert root.type == "program"
    assert [child.type for child in root.children] == ["package_declaration", "class_declaration"]
    assert first_error_line(root) is None


def test_modern_java_is_supported() -> None:
    assert error_line("record Point(int x, int y) {}\nsealed interface S permits A {}\n") is None
    assert error_line('class A { String s = """\n  text\n  """; }\n') is None
    assert error_line("class A { int m(Object o) { return switch (o) { case P(int x) -> x; default -> 0; }; } }") is None


def test_error_line_is_counted_from_1() -> None:
    assert error_line("class A {\n  int = ;\n}\n") == 2


def test_missing_semicolon_is_an_error() -> None:
    assert error_line("class A {\n  int x = 1\n}\n") == 2


def test_first_of_several_errors_is_reported() -> None:
    assert error_line("class A {\n  int = ;\n}\nclass B {\n  int = ;\n}\n") == 2


def test_java_25_module_import_is_an_error() -> None:
    # Known limitation (SPEC.md section 12): the grammar does not know it yet.
    assert error_line("import module java.base;\nclass A {}\n") == 1


def test_dotted_record_pattern_is_an_error() -> None:
    # Known limitation too: valid Java 21, but the grammar only knows simple names here.
    source = "class A { int m(Object o) { return switch (o) { case %s(var r) -> 1; default -> 0; }; } }"
    assert error_line(source % "Circle") is None
    assert error_line(source % "Shape.Circle") == 1


def test_deeply_nested_code_does_not_hit_the_recursion_limit() -> None:
    nested = "(" * 3000 + "1" + ")" * 3000
    assert error_line("class A {\n int x = " + nested + ";\n int = ;\n}\n") is not None


def test_null_character_in_a_string_or_comment_is_valid() -> None:
    # Legal Java, found in a real test file (Phase 7). The parser library
    # reads a null byte as the end of the input.
    assert error_line('class A {\n  String s = "a\0b";\n  // c\0d\n}\n') is None


def test_null_character_does_not_move_line_numbers() -> None:
    assert error_line('class A {\n  String s = "a\0b";\n  int = ;\n}\n') == 3
