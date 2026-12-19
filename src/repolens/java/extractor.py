"""Read everything RepoLens needs from one Java file (SPEC.md section 7b).

The extractor only READS a file. It does not decide what a name points to:
that is the resolver's job, as on the Python side.

What is read:
- the package declaration, for example `package com.shop.order;`
- the names of the top-level types (class, interface, enum, record,
  annotation)
- every import statement
- every class name the code uses, for example `Order` in `Order o;`. Classes
  of the same package need no import, so this is the only trace they leave.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tree_sitter import Node, Query, QueryCursor

from repolens.java.parser import JAVA, first_error_line, line_of, parse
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

# A query describes shapes to look for in the syntax tree. Tree-sitter finds
# all of them in one fast pass, and returns the nodes marked with an @label.
_NAMES = Query(
    JAVA,
    """
    ; Names used as a type: Order o; new Order(); List<Order>; extends Order;
    ; (Order) x; catch (Order e); Order.class ...
    (type_identifier) @used
    (record_pattern . (identifier) @used)           ; case Order(var id) ->

    ; Names in front of a dot or "::". They can also be variables, but then
    ; they are written in lower case and match no class.
    (method_invocation object: (identifier) @used)  ; Order.create()
    (field_access object: (identifier) @used)       ; Order.MAX
    (method_reference . (identifier) @used)         ; Order::new

    (annotation name: (identifier) @used)           ; @Order(1)
    (marker_annotation name: (identifier) @used)    ; @Order

    ; The Line in Order.Line belongs to Order. It is not a name of its own.
    (scoped_type_identifier
      [(type_identifier) (scoped_type_identifier) (generic_type)]
      (type_identifier) @member)

    ; Names this file declares itself, at any depth.
    (class_declaration name: (identifier) @declared)
    (interface_declaration name: (identifier) @declared)
    (enum_declaration name: (identifier) @declared)
    (record_declaration name: (identifier) @declared)
    (annotation_type_declaration name: (identifier) @declared)
    (type_parameter (type_identifier) @declared)    ; the T in class Box<T>
    """,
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
    # Class names the code uses but does not declare, with the first line that
    # uses each one, in order of appearance.
    uses: tuple[tuple[str, Evidence], ...] = ()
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
        uses=_used_names(root, source, rel_path) if error is None else (),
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


def _used_names(root: Node, source: str, rel_path: str) -> tuple[tuple[str, Evidence], ...]:
    """Find every class name the file uses without declaring it.

    The evidence is the first source line with that name. One line is enough:
    the question is WHETHER a file depends on a class, not how often.
    """
    found = QueryCursor(_NAMES).captures(root)
    declared = {_text(node) for node in found.get("declared", [])}
    members = {node.start_byte for node in found.get("member", [])}
    # Only "\n" ends a line for Tree-sitter. str.splitlines() would also split
    # at other characters, and then the line numbers would not match.
    lines = source.split("\n")

    uses: dict[str, Evidence] = {}
    # Tree-sitter does not promise an order, so sort by position in the file.
    for node in sorted(found.get("used", []), key=lambda node: node.start_byte):
        name = _text(node)
        if name in uses or name in declared or node.start_byte in members:
            continue
        line = line_of(node)
        uses[name] = Evidence(rel_path, line, " ".join(lines[line - 1].split()))
    return tuple(uses.items())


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
