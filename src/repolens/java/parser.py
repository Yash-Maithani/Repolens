"""Parse Java source code with Tree-sitter (decision D52).

Python ships a parser for its own language (the ast module), but not for
Java. Tree-sitter is a parser library, and tree-sitter-java is the Java
grammar it uses. This is the only file that loads them.

Two things differ from ast.parse:
- Tree-sitter never raises for broken code. It always returns a tree and
  marks the parts it could not understand as ERROR nodes, or adds a MISSING
  node where something (for example a semicolon) should have been.
- It works on UTF-8 bytes, not on text, and counts lines ("rows") from 0.

Both packages are pinned to exact versions in pyproject.toml, because a
different grammar could give a different tree, and so different output.
"""

from __future__ import annotations

import tree_sitter_java
from tree_sitter import Language, Node, Parser, Tree

JAVA = Language(tree_sitter_java.language())
_PARSER = Parser(JAVA)


def parse(source: bytes) -> Tree:
    """Parse UTF-8 encoded Java source. Never raises for invalid Java.

    A null byte is legal in a Java string or comment, but Tree-sitter reads it
    as the end of the input. A space has the same length, so every position
    and line number stays right (D94).
    """
    return _PARSER.parse(source.replace(b"\0", b" "))


def line_of(node: Node) -> int:
    """The line a node starts on, counted from 1 like an editor does."""
    return node.start_point[0] + 1


def first_error_line(root: Node) -> int | None:
    """Return the line of the first syntax error, or None if the code is valid.

    The tree is walked from top to bottom with an explicit stack (no
    recursion, so deeply nested code is no problem). Parts of the tree
    without an error are skipped, which keeps this fast.
    """
    stack = [root]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            return line_of(node)
        if node.has_error:
            # Reversed, so that the first child is on top and visited next.
            stack.extend(reversed(node.children))
    return None
