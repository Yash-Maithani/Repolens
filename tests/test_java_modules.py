"""Java files, module ids, source roots and broken files (SPEC.md section 7b)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import write_files
from repolens.java.analyzer import analyze
from repolens.java.extractor import extract_source
from repolens.model import FileError, Module, Observation
from repolens.scanner import scan_java_files


def ids(root: Path) -> dict[str, str]:
    return {module.path: module.id for module in analyze(root).modules}


def test_only_java_files_are_returned_sorted(tmp_path: Path) -> None:
    write_files(tmp_path, {"z/B.java": "", "A.java": "", "a.py": "", "C.class": "", "D.kt": ""})
    assert scan_java_files(tmp_path) == ["A.java", "z/B.java"]


def test_module_info_and_build_folders_are_skipped(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "src/module-info.java": "module shop {}",
            "src/A.java": "",
            "target/generated-sources/G.java": "",
            ".gradle/H.java": "",
            "build/I.java": "",
        },
    )
    assert scan_java_files(tmp_path) == ["src/A.java"]


def test_id_is_package_plus_file_name(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "src/main/java/com/shop/Order.java": "package com.shop;\nclass Order {}",
            "Main.java": "class Main {}",
            "src/main/java/com/shop/package-info.java": "package com.shop;",
        },
    )
    assert ids(tmp_path) == {
        "src/main/java/com/shop/Order.java": "com.shop.Order",
        "Main.java": "Main",
        "src/main/java/com/shop/package-info.java": "com.shop.package-info",
    }
    assert Module("Main", "java", "Main.java") in analyze(tmp_path).modules


def test_roots_come_from_the_folders(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "web/src/main/java/com/shop/A.java": "package com.shop;",
            "core/src/main/java/com/shop/B.java": "package com.shop;",
            "core/src/test/java/com/shop/BTest.java": "package com.shop;",
            "Main.java": "",
        },
    )
    assert analyze(tmp_path).language_roots == {
        "java": [".", "core/src/main/java", "core/src/test/java", "web/src/main/java"]
    }


def test_package_that_does_not_match_the_folder_is_observed(tmp_path: Path) -> None:
    write_files(tmp_path, {"src/wrong/A.java": "// hi\npackage com.shop;\nclass A {}"})
    result = analyze(tmp_path)
    assert [m.id for m in result.modules] == ["com.shop.A"]  # the declaration still wins
    assert result.language_roots == {"java": []}
    assert result.observations == [
        Observation("src/wrong/A.java", 2, "package com.shop;", "package does not match folder")
    ]


def test_same_id_twice_keeps_the_first_path(tmp_path: Path) -> None:
    source = "package com.shop;\nclass Config {}"
    write_files(
        tmp_path, {"web/com/shop/Config.java": source, "core/com/shop/Config.java": source}
    )
    result = analyze(tmp_path)
    assert result.modules == [Module("com.shop.Config", "java", "core/com/shop/Config.java")]
    assert result.errors == [FileError("web/com/shop/Config.java", None, "DuplicateModule")]


def test_syntax_error_is_reported_and_the_file_stays_a_module(tmp_path: Path) -> None:
    write_files(tmp_path, {"com/shop/A.java": "package com.shop;\nclass A {\n  int = ;\n}\n"})
    result = analyze(tmp_path)
    assert [m.id for m in result.modules] == ["com.shop.A"]
    assert result.errors == [FileError("com/shop/A.java", 3, "SyntaxError")]


def test_file_that_is_not_utf8_is_reported_and_stays_a_module(tmp_path: Path) -> None:
    # 0xE9 is an accented e in Latin-1, and not valid UTF-8 here.
    write_files(tmp_path, {"com/shop/A.java": b"package com.shop;\n// caf\xe9\nclass A {}\n"})
    result = analyze(tmp_path)
    assert [m.id for m in result.modules] == ["com.shop.A"]
    assert result.errors == [FileError("com/shop/A.java", None, "UnicodeDecodeError")]


def test_unreadable_file_is_only_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_files(tmp_path, {"A.java": "class A {}"})

    def fail(self: Path) -> bytes:
        raise PermissionError

    monkeypatch.setattr(Path, "read_bytes", fail)
    result = analyze(tmp_path)
    assert result.modules == []
    assert result.errors == [FileError("A.java", None, "OSError")]


def test_byte_order_mark_is_ignored(tmp_path: Path) -> None:
    write_files(tmp_path, {"com/shop/A.java": b"\xef\xbb\xbfpackage com.shop;\nclass A {}"})
    result = analyze(tmp_path)
    assert [m.id for m in result.modules] == ["com.shop.A"]
    assert result.errors == []


def test_exclude_patterns_apply_to_java(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/A.java": "", "b/B.java": ""})
    assert [m.path for m in analyze(tmp_path, exclude=["b/*"]).modules] == ["a/A.java"]


def test_package_name_ignores_spaces_comments_and_annotations() -> None:
    file = extract_source("@Deprecated\npackage com . /* here */ shop;", "package-info.java")
    assert file.package == "com.shop"


def test_all_kinds_of_top_level_types_are_found() -> None:
    source = (
        "class A { class Nested {} }\ninterface B {}\nenum C { X }\n"
        "record D(int x) {}\n@interface E {}\n"
    )
    assert extract_source(source, "A.java").types == ("A", "B", "C", "D", "E")
