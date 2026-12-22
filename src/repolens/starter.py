"""The starter repolens.yml that `repolens init` writes (SPEC.md section 7f).

The file works as it is: it only forbids loops between packages. The layers
are commented out, one per package found, because only the owner of the
project knows which package may use which.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from glob import escape

from repolens.model import Module

_HEAD = """\
# Architecture rules for RepoLens. Check them with: repolens check .
version: 1

# A layer is a named part of your code. "modules" lists patterns for module
# ids, and "may_use" lists the other layers it may depend on. Every other
# dependency from one layer to another is a violation. Modules in no layer are
# not checked.
#
# These are the packages RepoLens found, one layer each. Remove the "# " in
# front of the lines you need, then fill in may_use, for example:
#   may_use: [service]
#
"""

_TAIL = """
# Forbid loops between packages. Other values: modules, off.
no_cycles: packages
"""

# Names that YAML would read as true, false or null instead of text.
_YAML_WORDS = frozenset({"true", "false", "yes", "no", "on", "off", "y", "n", "null"})


def starter_config(modules: Iterable[Module]) -> str:
    """Return the text of the file. The same modules always give the same text."""
    by_language: dict[str, list[Module]] = {}
    for module in modules:
        by_language.setdefault(module.language, []).append(module)
    # A set: both languages can have a package of the same name, and one
    # pattern matches the modules of both.
    packages = sorted({p for found in by_language.values() for p in top_packages(found)})

    lines = ["# layers:"]
    used: set[str] = set()
    for package in packages:
        name = package.split(".")[-1]
        if name in used:
            name = package  # app.api and lib.api cannot both be "api"
        used.add(name)
        # json.dumps gives a quoted text that is also valid YAML.
        pattern = json.dumps(escape(package) + ".*", ensure_ascii=False)
        lines += [f"#   {_key(name)}:", f"#     modules: [{pattern}]", "#     may_use: []"]
    if not packages:
        lines = ["# (No packages found: all files are in one folder.)"]
    return _HEAD + "\n".join(lines) + "\n" + _TAIL


def top_packages(modules: Iterable[Module]) -> list[str]:
    """Return the first level of packages where the modules of one language differ.

    The part that all packages share says nothing, so it is skipped:
        com.shop.web.Page, com.shop.data.Store -> com.shop.data, com.shop.web
        app/web.py, tests/test_web.py          -> app, tests
    """
    packages = sorted({_package(module) for module in modules} - {()})
    if not packages:
        return []
    if len(packages) == 1:
        return [".".join(packages[0])]
    # In sorted order the first and the last differ the most, so what these
    # two share is shared by all.
    first, last = packages[0], packages[-1]
    shared = 0
    while shared < min(len(first), len(last)) and first[shared] == last[shared]:
        shared += 1
    return sorted({".".join(p[: shared + 1]) for p in packages if len(p) > shared})


def _package(module: Module) -> tuple[str, ...]:
    parts = tuple(module.id.split("."))
    if module.path.endswith("/__init__.py"):
        return parts  # an __init__.py is its package
    return parts[:-1]


def _key(name: str) -> str:
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", name) and name.lower() not in _YAML_WORDS:
        return name
    return json.dumps(name, ensure_ascii=False)
