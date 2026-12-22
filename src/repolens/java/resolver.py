"""Decide what the names in a Java file point to (SPEC.md section 7b).

As on the Python side there are two steps: find the class a name stands for,
then classify it as local, unresolved, stdlib or external, in that order (D7).

A target inside the repository is always a module id, so a FILE. One file can
hold several classes, so a lookup table maps every class to its file.
"""

from __future__ import annotations

from collections.abc import Iterable, Set
from dataclasses import dataclass

from repolens.java.extractor import JavaFile, JavaImport
from repolens.java.jdk_packages import JDK_PACKAGES
from repolens.java.modules import qualified
from repolens.model import Edge, EdgeKind, ImportClass, Module


@dataclass(frozen=True)
class JavaIndex:
    """What the repository declares, built once per scan."""

    types: dict[str, str]  # full name of a top-level type -> id of its module
    packages: frozenset[str]  # every package that has at least one file


def build_index(chosen: Iterable[tuple[Module, JavaFile]]) -> JavaIndex:
    """Collect every top-level type and every package of the repository.

    If two files declare the same type (Java itself would reject that), the
    first file wins. chosen is sorted by path, so the result never changes.
    """
    types: dict[str, str] = {}
    packages: set[str] = set()
    for module, file in chosen:
        packages.add(file.package)
        for name in file.types:
            types.setdefault(qualified(file.package, name), module.id)
    packages.discard("")  # classes in the default package cannot be imported
    return JavaIndex(types, frozenset(packages))


def is_local_package_wildcard(imp: JavaImport, index: JavaIndex) -> bool:
    """True for `import com.shop.*;` when com.shop is a package in the repository."""
    return imp.wildcard and not imp.static and ".".join(imp.parts) in index.packages


def resolve_import(imp: JavaImport, index: JavaIndex) -> tuple[str, ImportClass]:
    """Return (target, classification) for one import statement.

        import com.shop.Order;             -> com.shop.Order
        import com.shop.Order.Line;        -> com.shop.Order (Line is inside that file)
        import static com.shop.Money.max;  -> com.shop.Money (max is a member)
        import static com.shop.Money.*;    -> com.shop.Money
        import java.util.List;             -> java.util.List, stdlib
        import java.util.*;                -> java.util, stdlib

    Not for wildcard imports of a package in the repository: that statement
    does not say which classes it needs (see is_local_package_wildcard).
    """
    parts = imp.parts
    if imp.static and not imp.wildcard:
        parts = parts[:-1]  # the last part is a method or field, not a class
    name = ".".join(parts)

    # 1. LOCAL: the name, or the start of it, is a class of the repository.
    module_id = _local_class(parts, index)
    if module_id is not None:
        return module_id, ImportClass.LOCAL

    package = _package_part(parts, names_a_package=imp.wildcard and not imp.static)

    # 2. UNRESOLVED: the package is ours, but it has no such class.
    if package in index.packages:
        return name, ImportClass.UNRESOLVED

    # 3. STDLIB: the frozen list, never the installed JDK (D60).
    if package in JDK_PACKAGES:
        return name, ImportClass.STDLIB

    # 4. EXTERNAL: everything else.
    return name, ImportClass.EXTERNAL


def _local_class(parts: tuple[str, ...], index: JavaIndex) -> str | None:
    """Return the module of the longest part of a full name that is a class, or None.

    The whole name is tried first, then parts are dropped from the end. That
    finds the file of a nested class. One part alone is never enough: a full
    name always starts with a package.
    """
    for length in range(len(parts), 1, -1):
        module_id = index.types.get(".".join(parts[:length]))
        if module_id is not None:
            return module_id
    return None


def _package_part(parts: tuple[str, ...], names_a_package: bool) -> str:
    """Return the package of an imported name we have no class for.

    `java.util.Map.Entry` does not say where the package ends. Java code
    follows one convention almost everywhere: packages are lower case and
    classes start with an upper case letter. So the package ends before the
    first upper case part:   java.util | Map.Entry

    Without any upper case part, the last one is the class, unless the import
    names a package itself (`import java.util.*;`).
    """
    for position, part in enumerate(parts):
        if part[:1].isupper():
            return ".".join(parts[:position])
    return ".".join(parts if names_a_package else parts[:-1])


def resolve_uses(module: Module, file: JavaFile, index: JavaIndex) -> list[Edge]:
    """Return the edges for class names that no import statement names.

    When several classes share a name, Java picks one in a fixed order (Java
    Language Specification 6.4.1). The same order is used here:
    1. a class declared in this file   (already left out by the extractor)
    2. a class imported by its name    (its import is already an edge)
    3. a class of the same package     -> same_package edge
    4. a class from a wildcard import  -> import edge, the import is the evidence

    Names that match nothing here, such as String, give no edge.
    """
    imported_names = {imp.parts[-1] for imp in file.imports if not imp.wildcard}
    wildcards = [imp for imp in file.imports if is_local_package_wildcard(imp, index)]

    edges: list[Edge] = []
    same_package: set[str] = set()  # targets that already have their edge
    for name, evidence in file.uses:
        if name in imported_names:
            continue
        target = index.types.get(qualified(file.package, name))
        if target is not None:
            # One edge per file, even if it declares two of the used classes.
            # uses is in order of appearance, so the first line is kept.
            if target != module.id and target not in same_package:
                same_package.add(target)
                edges.append(
                    Edge(module.id, target, EdgeKind.SAME_PACKAGE, ImportClass.LOCAL, evidence)
                )
            continue
        for imp in wildcards:
            target = index.types.get(qualified(".".join(imp.parts), name))
            if target is not None and target != module.id:
                edges.append(
                    Edge(module.id, target, EdgeKind.IMPORT, ImportClass.LOCAL, imp.evidence)
                )
    return edges


def resolve_full_names(
    module: Module, file: JavaFile, index: JavaIndex, known: Set[str]
) -> list[Edge]:
    """Return the edges for classes written with their full name (D108).

        com.shop.Order o;       -> com.shop.Order
        com.shop.Order.Line l;  -> com.shop.Order (Line is inside that file)
        com.shop.Util.run();    -> com.shop.Util (run is a method)

    known: the modules this file already has an edge to. They get no second
    one, because the question is WHETHER a file depends on another. A name
    that is no class of the repository gives nothing: without an import there
    is no way to tell a class of a library from a field of a variable.
    """
    edges: list[Edge] = []
    done = {module.id, *known}
    for parts, evidence in file.full_names:  # in order of appearance: the first line is kept
        target = _local_class(parts, index)
        if target is not None and target not in done:
            done.add(target)
            edges.append(Edge(module.id, target, EdgeKind.QUALIFIED, ImportClass.LOCAL, evidence))
    return edges
