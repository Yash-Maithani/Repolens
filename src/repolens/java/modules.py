"""Java module ids and source roots (SPEC.md section 7b, decision D53).

One .java file is one module. Its id is the package declaration plus the
file name, because that is how Java itself names the main class of a file:

    src/main/java/com/shop/Order.java with `package com.shop;` -> com.shop.Order

So ids do not depend on the folder layout, which differs between projects
(src/main/java, src/test/java, several build modules in one repository).
"""

from __future__ import annotations

from collections.abc import Iterable

from repolens.java.extractor import JavaFile
from repolens.model import FileError, Module, Observation

LANGUAGE = "java"
DUPLICATE_MODULE = "DuplicateModule"
REASON_FOLDER = "package does not match folder"


def module_id(file: JavaFile) -> str:
    stem = file.path.split("/")[-1][: -len(".java")]
    return qualified(file.package, stem)


def qualified(package: str, name: str) -> str:
    """Put a package in front of a name. The default package ("") adds nothing."""
    return f"{package}.{name}" if package else name


def pick_modules(
    files: Iterable[JavaFile],
) -> tuple[list[tuple[Module, JavaFile]], list[FileError]]:
    """Give every file a module id. When two files get the same id, keep the first.

    files must be sorted by path, so "first" is the same on every machine.
    Two files can share an id when a repository has several build modules.
    Each later file becomes a DuplicateModule error and is not analysed (D56).
    """
    chosen: dict[str, tuple[Module, JavaFile]] = {}
    errors: list[FileError] = []
    for file in files:
        mod_id = module_id(file)
        if mod_id in chosen:
            errors.append(FileError(file.path, None, DUPLICATE_MODULE))
        else:
            chosen[mod_id] = (Module(mod_id, LANGUAGE, file.path), file)
    return list(chosen.values()), errors


def source_root(file: JavaFile) -> str | None:
    """Return the folder that the package path starts from, or None if it does not fit.

    src/main/java/com/shop/Order.java with `package com.shop;` -> "src/main/java"
    The same file with `package com.other;`                     -> None
    """
    folders = file.path.split("/")[:-1]
    package = file.package.split(".") if file.package else []
    split_at = len(folders) - len(package)
    if split_at < 0 or folders[split_at:] != package:
        return None
    return "/".join(folders[:split_at]) or "."


def describe_roots(files: Iterable[JavaFile]) -> tuple[list[str], list[Observation]]:
    """Return the sorted source roots, and an Observation per misplaced file.

    Roots are only information for the reader. Resolution never uses them.
    """
    roots: set[str] = set()
    observations: list[Observation] = []
    for file in files:
        root = source_root(file)
        if root is not None:
            roots.add(root)
        elif file.package_evidence is not None:
            found = file.package_evidence
            observations.append(Observation(file.path, found.line, found.text, REASON_FOLDER))
    return sorted(roots), observations
