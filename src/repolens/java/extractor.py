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
- every full name the code uses, for example `com.shop.Order` in
  `com.shop.Order o;`. It needs no import either.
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

_TYPE_NAMES = frozenset({"type_identifier", "scoped_type_identifier", "generic_type"})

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

# Full names, for example com.shop.Order. Each inner part of a name is found
# too (com.shop inside com.shop.Order); _full_names keeps only the whole name.
_FULL_NAMES = Query(
    JAVA,
    """
    (scoped_type_identifier) @type                       ; com.shop.Order o;
    (annotation name: (scoped_identifier) @type)         ; @com.shop.Order(1)
    (marker_annotation name: (scoped_identifier) @type)  ; @com.shop.Order

    ; com.shop.Order.MAX, com.shop.Order.create(), com.shop.Order::new. The
    ; same shape is also a field of a variable: order.customer.name
    (field_access) @expression

    ; Every way to declare a variable, a parameter or a field.
    (variable_declarator name: (identifier) @variable)
    (formal_parameter name: (identifier) @variable)
    (catch_formal_parameter name: (identifier) @variable)
    (enhanced_for_statement name: (identifier) @variable)
    (resource name: (identifier) @variable)
    (lambda_expression parameters: (identifier) @variable)
    (inferred_parameters (identifier) @variable)
    (instanceof_expression name: (identifier) @variable)
    (type_pattern (identifier) @variable)
    (record_pattern_component (identifier) @variable)
    (enum_constant name: (identifier) @variable)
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
    # Full names in the code, as parts, with the first line of each one, in
    # order of appearance. Most of them are fields of a variable or classes
    # of a library: only the resolver knows which ones are in the repository.
    full_names: tuple[tuple[tuple[str, ...], Evidence], ...] = ()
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
        full_names=_full_names(root, source, rel_path) if error is None else (),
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


def _full_names(
    root: Node, source: str, rel_path: str
) -> tuple[tuple[tuple[str, ...], Evidence], ...]:
    """Find every dotted name that can start with a package.

    In an expression, a variable wins over a package of the same name (Java
    Language Specification 6.4.2). A variable counts for the whole file, not
    only where Java has it in scope. In front of a type name Java never looks
    for variables, so there a variable changes nothing.
    """
    found = QueryCursor(_FULL_NAMES).captures(root)
    variables = {_text(node) for node in found.get("variable", [])}
    nodes = [(node, False) for node in found.get("type", [])]
    nodes += [(node, True) for node in found.get("expression", [])]
    # com.shop and com.shop.Order start at the same place: the longest first.
    nodes.sort(key=lambda pair: (pair[0].start_byte, -pair[0].end_byte))
    lines = source.split("\n")  # as in _used_names

    names: dict[tuple[str, ...], Evidence] = {}
    seen_start = -1
    for node, is_expression in nodes:
        if node.start_byte == seen_start:
            continue  # the start of a name that is already read
        parts = _full_name_parts(node)
        if not parts:
            continue
        seen_start = node.start_byte
        if parts in names or (is_expression and parts[0] in variables):
            continue
        line = line_of(node)
        names[parts] = Evidence(rel_path, line, " ".join(lines[line - 1].split()))
    return tuple(names.items())


def _full_name_parts(node: Node) -> tuple[str, ...]:
    """The parts of a dotted name, or () if it is more than names and dots.

    Type arguments and annotations inside the name are left out:
    com.shop.Box<String>.Line -> ("com", "shop", "Box", "Line")
    shop().Order starts with a method call -> ()
    """
    parts: list[str] = []
    while node.type not in ("identifier", "type_identifier"):
        if node.type == "field_access":
            parts.append(_text(node.child_by_field_name("field")))
            node = node.child_by_field_name("object")
        elif node.type == "scoped_identifier":
            parts.append(_text(node.child_by_field_name("name")))
            node = node.child_by_field_name("scope")
        elif node.type in ("scoped_type_identifier", "generic_type"):
            names = [child for child in node.named_children if child.type in _TYPE_NAMES]
            if node.type == "scoped_type_identifier":
                parts.append(_text(names[-1]))
            node = names[0]
        else:
            return ()
    parts.append(_text(node))
    return tuple(reversed(parts))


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
