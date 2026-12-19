"""Read everything RepoLens needs from one Java file (SPEC.md section 7b).

The extractor only READS a file. It does not decide what a name points to:
that is the resolver's job, as on the Python side.

What is read:
- the package declaration, for example `package com.shop.order;`
- the names of the top-level types (class, interface, enum, record,
  annotation)
- every import statement
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tree_sitter import Node

from repolens.java.parser import first_error_line, line_of, parse
from repolens.model import Evidence, FileError

TYPE_DECLARATIONS = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "enum_declaration",
        "record_declaration",
        "annotation_type_declaration",
    }
)


@dataclass(frozen=True)
class JavaImport:
    """One import as written in the source.

    - `import com.shop.Order;`           -> parts=("com", "shop", "Order")
    - `import com.shop.*;`               -> parts=("com", "shop"), wildcard=True
    - `import static com.shop.Money.max;` -> parts=("com", "shop", "Money", "max"), static=True
    """

    parts: tuple[str, ...]
    static: bool
    wildcard: bool
    evidence: Evidence


@dataclass(frozen=True)
class JavaFile:
    """One Java file as written in the source, before resolution.

    If error is set, the package and the types hold whatever could still be
    read, so other files can be resolved against this one.
    """

    path: str
    package: str = ""  # "" is the default package (no package declaration)
    package_evidence: Evidence | None = None
    types: tuple[str, ...] = ()  # names of the top-level types, in source order
    imports: tuple[JavaImport, ...] = ()
    error: FileError | None = None


def extract_file(repo_root: Path, rel_path: str) -> JavaFile | FileError:
    """Read and analyse one file. rel_path is repo-relative POSIX.

    A file that cannot be read at all gives only a FileError: without its
    package declaration nobody can know its module id (D58).
    """
    try:
        data = (repo_root / rel_path).read_bytes()
    except OSError:
        return FileError(rel_path, None, "OSError")

    # Java files do not name their encoding. UTF-8 is the javac default.
    # "utf-8-sig" also drops a byte order mark, which some editors add.
    try:
        return extract_source(data.decode("utf-8-sig"), rel_path)
    except UnicodeDecodeError:
        # The names we need are almost always plain ASCII, so a replaced
        # character elsewhere does not matter for the package and the types.
        text = data.decode("utf-8-sig", errors="replace")
        error = FileError(rel_path, None, "UnicodeDecodeError")
        return extract_source(text, rel_path, error)


def extract_source(source: str, rel_path: str, error: FileError | None = None) -> JavaFile:
    """Analyse source text. rel_path is only used for evidence and errors.

    error is an earlier problem with the file. Each file reports one error,
    so a syntax error is only looked for when there is no earlier problem.
    """
    root = parse(source.encode("utf-8")).root_node
    if error is None:
        error_line = first_error_line(root)
        if error_line is not None:
            error = FileError(rel_path, error_line, "SyntaxError")

    package = ""
    package_evidence = None
    types: list[str] = []
    imports: list[JavaImport] = []
    for node in root.named_children:
        if node.type == "package_declaration":
            package = ".".join(_declared_name(node))
            package_evidence = _statement_evidence(node, rel_path)
        elif node.type in TYPE_DECLARATIONS:
            types.append(_text(node.child_by_field_name("name")))
        elif node.type == "import_declaration":
            imports.append(_import(node, rel_path))

    return JavaFile(
        path=rel_path,
        package=package,
        package_evidence=package_evidence,
        types=tuple(types),
        imports=tuple(imports),
        error=error,
    )


def _import(node: Node, rel_path: str) -> JavaImport:
    words = {child.type for child in node.children}  # includes "static" and "asterisk"
    return JavaImport(
        parts=_declared_name(node),
        static="static" in words,
        wildcard="asterisk" in words,
        evidence=_statement_evidence(node, rel_path),
    )


def _declared_name(declaration: Node) -> tuple[str, ...]:
    """The dotted name inside a package or import declaration, as parts.

    `package com.shop;` -> ("com", "shop"). Only the name tokens are used, so
    spaces or comments inside the name (legal in Java) do not matter.
    """
    for child in declaration.named_children:
        if child.type in ("identifier", "scoped_identifier"):
            return _name_parts(child)
    return ()


def _name_parts(node: Node) -> tuple[str, ...]:
    # Tree-sitter nests dotted names to the left: a.b.c is ((a . b) . c).
    # So read the last part, then step into the rest, and reverse at the end.
    parts: list[str] = []
    while node.type == "scoped_identifier":
        parts.append(_text(node.child_by_field_name("name")))
        node = node.child_by_field_name("scope")
    parts.append(_text(node))
    return tuple(reversed(parts))


def _statement_evidence(node: Node, rel_path: str) -> Evidence:
    """First line of the statement, and its full text with whitespace collapsed (as D12)."""
    return Evidence(rel_path, line_of(node), " ".join(_text(node).split()))


def _text(node: Node) -> str:
    return node.text.decode("utf-8")
