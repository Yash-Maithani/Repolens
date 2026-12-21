# RepoLens Specification

This file says what RepoLens must do. Status and decisions live in PROGRESS.md.

Every requirement has a label:

- [C] Confirmed by the owner.
- [A] Assumption. Needs owner approval before it counts.
- [F] Future. Not part of the current phase.

## 1. Promise

[C] RepoLens helps developers understand and enforce dependency boundaries in Python and Java projects, without writing custom architecture tests and without uploading source code.

## 2. Users and problems

[C] Developers and teams whose projects slowly break their intended layers (controller -> service -> repository) and grow import cycles.

## 3. Non-goals

- [C] No AI.
- [C] No cloud service.
- [C] No account.
- [C] No runtime analysis and no call-graph analysis.
- [C] Static imports only in v1.

## 4. Commands

### Phases 1 to 5

- [C] `repolens scan <path> [-o FILE] [--exclude PATTERN]... [--config FILE]`
  - Scans the project at `<path>` and writes the JSON output (section 8).
  - Without `-o`, the JSON goes to standard output.
  - With `-o FILE`, the JSON goes to FILE.
  - `--exclude PATTERN` can be given many times. A `.py` or `.java` file is skipped if its repo-relative POSIX path matches any pattern, using `fnmatch` rules with case-sensitive matching on every machine. `*` also matches `/`, so `--exclude "tests/fixtures/*"` skips everything below `tests/fixtures`. Excluded files are not modules: they are removed before source roots are detected and are never read. The same inputs (files and patterns, in any order) always give byte-identical output.
  - `--config FILE` names the rules file (section 7c). Without it, `repolens.yml` in the scanned folder is used if it exists. Violations do not change the exit code of `scan`.

- [C] `repolens check <path> [--config FILE] [--baseline FILE] [--exclude PATTERN]... [--format text|github]`
  - Scans the project, checks its rules and compares the violations with the baseline (section 7d). Exit code 1 if there is a new violation, else 0.
  - A config is required: without `--config` and without `repolens.yml` in the scanned folder, the command stops with exit code 2.
  - `--baseline FILE` names the baseline. Without it, `repolens-baseline.json` in the scanned folder is used if it exists.
- [C] `repolens baseline update <path> [--config FILE] [--baseline FILE] [--exclude PATTERN]...`
  - Writes all current violations to the baseline (default `repolens-baseline.json` in the scanned folder), replacing it. A config is required. The folder of the baseline file is checked before the scan.

### Future

- [F] `repolens init`

### Exit codes

| Code | Meaning | Label |
| --- | --- | --- |
| 0 | Success. This includes a scan where some files had errors (they are listed in `errors`). | [C] |
| 1 | `check` found a violation that is not in the baseline. | [C] |
| 2 | Bad path, bad arguments, a config or baseline that is missing or wrong, or an output file that cannot be written. A clear message goes to stderr. Output folders, the config and the baseline are checked BEFORE the scan starts, so these mistakes fail fast. | [C] |

## 5. Data model

[C] Python and Java both produce these same structures.

| Structure | Fields |
| --- | --- |
| Module | id, language, path |
| Evidence | file, line, text |
| Edge | source, target, kind, classification, evidence |
| Observation | file, line, text, reason |

| Enum | Values |
| --- | --- |
| EdgeKind | `import`, `same_package`, `dynamic` |
| ImportClass | `local`, `stdlib`, `external`, `unresolved` |

- [C] Python module id is the dotted module name, for example `app.auth.service`. Java module ids are described in section 7b.
- [C] `path` is repo-relative and uses POSIX `/` separators.
- [C] A package's `__init__.py` gets the package's id. Example: `app/auth/__init__.py` has id `app.auth`.
- [C] Module ids are relative to a source root. A file's id comes from the LONGEST root that contains it. Example: with roots `["src", "."]`, `src/mypkg/x.py` has id `mypkg.x` and `tests/test_x.py` has id `tests.test_x`.
- [C] Shadowed modules: when two files map to the same id, the file under the EARLIER root in the roots list wins (like Python's `sys.path` order). Example: with roots `["src", "."]`, `src/app/x.py` wins over `app/x.py`. The other file is not added to `modules` and is not analysed. It goes into `errors` as `{file, line: null, type: "ShadowedModule"}`.
- [C] Within one root, a package's `__init__.py` wins over a module file with the same id (`app/auth/__init__.py` over `app/auth.py`), as in Python's import system. The module file is reported as `ShadowedModule`.
- [C] Folders and files whose names are not valid Python identifiers (for example `my-scripts/run.py`) are still scanned. Their module id uses the path parts as they are (`my-scripts.run`). Nothing can import them, which is fine.
- [C] `Edge.source` and `Edge.target` are module ids. For `stdlib`, `external` and `unresolved` targets, there is no local module to point to, so the target is the dotted name from the import (see section 7 for from-imports).
- [C] `Evidence.file` is the repo-relative POSIX path of the importing file.
- [C] `Evidence.line` is the first line of the statement (`lineno`). `Evidence.text` is the full statement from `ast.get_source_segment`, with every run of whitespace collapsed to one space.
- [C] `language` is the lowercase string `python` or `java`.

## 6. Python import classification

[C] Each import is classified by checking these rules in this order. The first rule that matches wins.

1. `local`: the import resolves to a module in the repository.
2. `unresolved`: the top-level name is a local module or package but the module does not exist, or a relative import goes above the source root.
3. `stdlib`: the top-level name is in RepoLens's frozen stdlib list (below).
4. `external`: everything else. Installed packages are never checked, so the output does not depend on the machine.

[C] If the top-level name is a local module or package, the import can only be `local` or `unresolved`, never `stdlib`. This matches real Python, where a local package shadows the stdlib one. Example: with a local `logging/__init__.py` and no `logging/handlers.py`, `import logging.handlers` is `unresolved`.

[C] The stdlib list is frozen in `src/repolens/python/stdlib_names.py`. It is the UNION of the stdlib top-level names for Python 3.10, 3.11, 3.12 and 3.13, so removed modules such as `distutils` and the PEP 594 modules still count as stdlib. `sys.stdlib_module_names` is never used at run time. A test asserts that `set(sys.stdlib_module_names)` is a subset of the frozen list, and CI runs it on every supported Python version.

[C] Classification and resolution are separate steps.

## 7. Python resolution rules

- [C] Source roots: roots = `["src", "."]` if `./src` holds packages or `.py` files AND `src/__init__.py` does not exist, else `["."]`. The order matters: absolute imports try the roots in list order.
- [C] If `src/__init__.py` exists, `src` is a normal package, not a source root. Roots are `["."]`, so `from src.app import x` resolves against `src.app`.
- [C] Every `.py` file in the repository is scanned, including files outside `src/`.
- [C] Absolute imports: `import a.b.c` resolves to the module `a.b.c`.
- [C] Relative imports use the `level` (number of leading dots) to move up from the importer's package.
- [C] `from . import x` inside an `__init__.py` resolves against that package. Example: in `app/auth/__init__.py`, it resolves to `app.auth.x`.
- [C] Local from-imports: `from pkg import name` resolves to `pkg.name` if that is a known module, otherwise to `pkg`.
- [C] Non-local from-imports: the target is the module part only. Example: `from os import path` has target `os`. RepoLens cannot know whether `path` is a submodule without checking the environment.
- [C] Namespace packages (folders without `__init__.py`) count as packages.
- [C] A literal `importlib.import_module("x")` or `__import__("x")` produces a `dynamic` edge. It goes through the same resolver as an absolute import (level 0) to get its classification. Its kind stays `dynamic`.
- [C] A call with a non-literal argument, such as `importlib.import_module(name)`, produces an Observation, never an Edge.
- [C] A relative dynamic import, such as `importlib.import_module(".x", package=__name__)`, produces an Observation with reason `relative dynamic import`. No edge in v1.
- [C] Edges that are identical in every field are removed, so each appears once.
- [C] The resolver's signature is `resolve(importer: Module, module: str | None, names: list[str], level: int, known_modules: collections.abc.Set[str]) -> list[tuple[str, ImportClass]]`. `known_modules` may be a `set` or a `frozenset`.

## 7b. Java rules

[C] Java files are parsed with Tree-sitter (`tree-sitter` and `tree-sitter-java`, pinned to exact versions so every machine gets the same output).

### Files and modules

- [C] Every `.java` file is scanned, except `module-info.java`. `package-info.java` is a normal module.
- [C] One file is one module. Its id is the `package` declaration plus the file name. Example: `src/main/java/com/shop/Order.java` with `package com.shop;` has id `com.shop.Order`. A file without a package declaration has its file name as id.
- [C] If two files have the same id, the first path in sorted order is the module. Each other file is not analysed and goes into `errors` as `{file, line: null, type: "DuplicateModule"}`.
- [C] `language_roots.java` lists the source roots, sorted. A file's root is its folder without the package part (`src/main/java` in the example). Roots are information only; resolution does not use them.
- [C] A file whose folder does not end with its package gives an Observation with reason `package does not match folder`. Its line and text are those of the package declaration.
- [C] A file with a syntax error is a module, but gives no edges. It goes into `errors` as `SyntaxError` with the line of the first error. Other files can still import its classes.
- [C] Files are read as UTF-8. A file that is not valid UTF-8 is handled the same way, as `UnicodeDecodeError` with line null. A file that cannot be read at all is only listed in `errors` as `OSError`: without its package declaration it has no id.

### Imports

- [C] The target of a local import is the module (file) that declares the class. A nested class belongs to the file of its outer class.

| Import | Target |
| --- | --- |
| `import com.shop.Order;` | `com.shop.Order` |
| `import com.shop.Order.Line;` | `com.shop.Order` |
| `import static com.shop.Money.round;` | `com.shop.Money` |
| `import static com.shop.Money.*;` | `com.shop.Money` |
| `import java.util.*;` | `java.util` |

- [C] Classification, first match wins:
  1. `local`: the name, or the start of it, is a top-level class in the repository.
  2. `unresolved`: the package is in the repository, but the class is not.
  3. `stdlib`: the package is in the frozen JDK list `src/repolens/java/jdk_packages.py`, the union of Java 8, 11, 17, 21 and 25. The installed JDK is never used.
  4. `external`: everything else.
- [C] For rules 2 to 4, the package ends before the first part that starts with an upper case letter.
- [C] A wildcard import of a package in the repository gives one `import` edge for each file whose classes are used. The evidence is the import statement. If no class of the package is used, there is no edge.
- [C] An import that points to the importing file itself gives no edge.

### Same-package references

- [C] A `same_package` edge is made when a file uses the name of a top-level class that another file of the same package declares.
- [C] A use is: the name as a type, `N.method()`, `N.CONST`, `N::method`, or `@N`. Comments and strings are not code.
- [C] There is no edge if the file declares a class or type parameter with that name, or imports that name. This is the order Java uses: own classes, imports by name, same package, wildcard imports.
- [C] A class or type parameter that the file declares counts for the whole file, not only where Java has it in scope.
- [C] There is at most one `same_package` edge from one file to another. The evidence is the first source line that uses the name, with whitespace collapsed.

## 7c. Architecture rules

[C] The rules are in a YAML file. It is read with a safe loader, so it can never run code.

```yaml
version: 1
layers:
  controller:
    modules: ["com.shop.controller.*"]
    may_use: [service]
  service:
    modules: ["com.shop.service.*"]
    may_use: [repository]
  repository:
    modules: ["com.shop.repository.*"]
    may_use: []
no_cycles: packages
```

### The file

- [C] `version` is required and must be `1`. `layers` and `no_cycles` are optional. Each layer needs a non-empty list `modules`.
- [C] A layer without `may_use` may use no other layer.
- [C] Every mistake stops the command with exit code 2 and a message: an unknown or repeated key, a wrong type, or a `may_use` name that is not a layer.
- [C] Patterns match module ids, case-sensitive, with the wildcards of `--exclude`. A pattern that ends in `.*` also matches the name before it, so `app.service.*` matches `app.service`.
- [C] A module that belongs to two layers is a mistake too (exit code 2).
- [C] A pattern that matches no module gives a warning on stderr.

### The rules

- [C] Only resolved dependencies count: classification `local` and kind `import` or `same_package`. Dynamic edges never break a rule.
- [C] `layers`: a module may use modules of its own layer and of the layers in `may_use`. Any other edge from one layer to another is a violation. Modules in no layer are not checked.
- [C] `no_cycles: modules` forbids every cycle in `cycles`. `no_cycles: packages` forbids loops between packages: the graph has one node per package, and edges inside a package do not count. `off` is the default.
- [C] The package of a module is its id without the last part. A Python `__init__.py` belongs to its own package. Modules without a package are together in a package named `.`.
- [C] A Python folder without `__init__.py` can be the target of an import. It is checked like a module, and it is a package.

## 7d. Baseline and check

[C] The baseline lists the violations that are accepted for now. `check` fails only on violations that are not in it.

```json
{
  "fingerprints": [
    {
      "kind": "import",
      "rule": "layers",
      "source": "app.controller.web",
      "target": "app.repository.orders"
    }
  ],
  "version": 1
}
```

### The baseline file

- [C] A fingerprint is rule (`layers` or `no_cycles`), source, target and edge kind (`import` or `same_package`). Never a line number, so editing a file does not make an old violation new. Moving or renaming a module does.
- [C] A layer violation has one fingerprint. A cycle violation has one per edge, and it is known only if all of them are in the baseline. So a new edge that makes an accepted loop bigger is a new violation.
- [C] Several import lines with the same source, target and kind give one fingerprint.
- [C] The file is written like the JSON output: keys and fingerprints sorted, no duplicates, UTF-8, `\n` line endings, `json.dumps(..., sort_keys=True, indent=2, ensure_ascii=False)` plus a final newline.
- [C] A broken baseline stops the command with exit code 2: wrong JSON, a repeated key or fingerprint, a missing or unknown key, an unknown rule or kind, or an empty value.

### What `check` prints

- [C] One line per new layer violation: `file:line: layers: source (layer) -> target (layer)`. A new loop is one line `no_cycles: loop between <level> <members>`, then one indented `file:line: source -> target` line per edge. A kind other than `import` is added as ` [same_package]`. Sorted like `violations` (section 8).
- [C] Then a summary: `N new violations`, plus `, M known from the baseline` if a baseline was used.
- [C] Baseline fingerprints that no current violation has give a note to run `repolens baseline update`, but do not fail the check.
- [C] `--format github` writes each new violation as a GitHub error annotation (`::error file=...,line=...,title=...::message`), one per edge for a loop, escaped as in GitHub's toolkit. The note becomes a `::notice`. File paths get the scanned folder, relative to the current folder, in front, because GitHub needs paths from the repository root. If the scanned folder is not inside the current folder, the paths are left as they are.
- [C] Files with syntax errors never change the exit code.

### GitHub Action

- [C] `action.yml` in the repository root is a composite action. It sets up Python, installs RepoLens from the action's own folder and runs `repolens check --format github`. Inputs: `path` (default `.`), `config`, `baseline`, `exclude` (one pattern per line) and `python-version` (default `3.12`). Inputs reach the script only through environment variables.
- [C] The CI job `architecture` runs the action on RepoLens itself, with `repolens.yml` and `repolens-baseline.json` in the repository root.

## 8. JSON output v3

- [C] Top-level keys: `schema_version`, `language_roots`, `modules`, `edges`, `observations`, `errors`, `cycles`, `violations`.
- [C] `schema_version` is the integer `3`. Version 1 had no `cycles` key, version 2 had no `violations` key.
- [C] `language_roots` maps a language to its list of roots in resolution order, for example `{"python": ["src", "."]}`. A language is listed only if the scan found modules of it. Java roots: see section 7b.
- [C] `modules` are sorted by `id`.
- [C] `edges` are sorted by `(source, target, kind, evidence.line)`.
- [C] `observations` are sorted by `(file, line, reason)`.
- [C] Each entry in `errors` has `file`, `line` (or null) and `type` (for example `SyntaxError`, `UnicodeDecodeError`, `ShadowedModule` or `DuplicateModule`). The error message is never stored, because it changes between Python versions. Errors are sorted by `(file, line, type)`.
- [C] No path or module id in the output contains a backslash. The text of evidence and observations is copied from the source code, so it may contain one. It is kept as written, except that whitespace is collapsed.
- [C] Graph (Phase 2): a directed graph built only from edges with classification `local` and kind `import` or `same_package`. Dynamic, stdlib, external and unresolved edges are never part of it, because a cycle is an architecture rule and only resolved dependencies count for rules. Python and Java each have their own graph, so a Python module and a Java class with the same id are never mixed up.
- [C] Cycle: a strongly connected component of that graph with more than one module, or a single module that imports itself. Components are found with Tarjan's algorithm, written iteratively (no recursion) so large repositories cannot hit Python's recursion limit.
- [C] Each entry in `cycles` is `{"modules": [...], "edges": [...]}`: the sorted module ids of the cycle, and the graph edges whose source and target are both in the cycle, sorted like `edges`. The `cycles` list is sorted by each cycle's first module id.
- [C] `violations` is `null` if no config was used, and a list (maybe empty) if the rules were checked. Layer violations come first, sorted like `edges`; then cycle violations, sorted by their members.
  - Layer: all fields of the edge, plus `rule` (`"layers"`), `source_layer` and `target_layer`.
  - Cycle: `rule` (`"no_cycles"`), `level` (`"modules"` or `"packages"`), the sorted `members`, and the `edges` between them.
- [C] The text is produced with `json.dumps(sort_keys=True, indent=2, ensure_ascii=False)` plus a trailing newline.

### Example

[C] A 3-file project:

```text
app/__init__.py      (empty)
app/repo.py          line 1: import sqlite3
app/service.py       line 1: import os
                     line 2: from app import repo
```

Output of `repolens scan .`:

```json
{
  "cycles": [],
  "edges": [
    {
      "classification": "stdlib",
      "evidence": {
        "file": "app/repo.py",
        "line": 1,
        "text": "import sqlite3"
      },
      "kind": "import",
      "source": "app.repo",
      "target": "sqlite3"
    },
    {
      "classification": "local",
      "evidence": {
        "file": "app/service.py",
        "line": 2,
        "text": "from app import repo"
      },
      "kind": "import",
      "source": "app.service",
      "target": "app.repo"
    },
    {
      "classification": "stdlib",
      "evidence": {
        "file": "app/service.py",
        "line": 1,
        "text": "import os"
      },
      "kind": "import",
      "source": "app.service",
      "target": "os"
    }
  ],
  "errors": [],
  "language_roots": {
    "python": [
      "."
    ]
  },
  "modules": [
    {
      "id": "app",
      "language": "python",
      "path": "app/__init__.py"
    },
    {
      "id": "app.repo",
      "language": "python",
      "path": "app/repo.py"
    },
    {
      "id": "app.service",
      "language": "python",
      "path": "app/service.py"
    }
  ],
  "observations": [],
  "schema_version": 3,
  "violations": null
}
```

Keys appear in alphabetical order because of `sort_keys=True`.

## 9. Phases

| Phase | Deliverable | Label |
| --- | --- | --- |
| 1 | Scanner, Python AST imports and resolution, deterministic JSON | [C] |
| 2 | Dependency graph and cycle detection | [C] |
| 3 | Java with Tree-sitter, including same-package references | [C] |
| 4 | YAML layers and architecture rules | [C] |
| 5 | `check` command, baseline with fingerprints (rule + source + target + edge kind, never line numbers), GitHub Action | [C] |
| 6 | Self-contained HTML report | [F] |
| 7 | Real-world testing (including TraceX), documentation, release | [F] |

## 10. Phase 1 acceptance criteria

[C] Phase 1 is done when all of these tests pass with `pytest -q`. Tests use small fixture projects in `tests/fixtures/`.

### Scanner, roots, extractor, stdlib list and output

- Scanner: ignored folders are skipped; paths are POSIX and relative; paths are sorted.
- Roots: a flat project gives `["."]`; a src project gives `["src", "."]`; a project with `src/__init__.py` gives `["."]`.
- Module ids: `src/mypkg/x.py` -> `mypkg.x` and `tests/test_x.py` -> `tests.test_x` (longest root wins).
- Shadowed modules: with `src/app/x.py` and `app/x.py`, only `src/app/x.py` is a module; `app/x.py` is a `ShadowedModule` error.
- CLI: a bad `-o` folder exits 2 before the scan starts.
- Extractor:
  - absolute import
  - `from` import
  - relative import with level 1 and level 2
  - function-level import
  - import inside try/except
  - literal `importlib.import_module` gives a `dynamic` edge
  - non-literal `importlib.import_module` gives an Observation
  - a file with a syntax error goes into the errors list, and the scan continues
- Stdlib list: `set(sys.stdlib_module_names)` is a subset of the frozen list.
- Output: scanning the same fixture twice gives byte-identical output; no backslashes in any path or module id; no absolute paths.

### Resolver (these fail until the owner writes `resolve()`)

- `import app.auth` -> `app/auth.py` or `app/auth/__init__.py` -> local
- `from app import auth`: `app.auth` if that module exists, else `app`
- `from . import x` and `from ..core import y` resolve relative to the importer
- `from . import x` inside `app/auth/__init__.py` -> `app.auth.x`
- a relative import above the root -> unresolved
- src layout: `import mypkg.x` resolves under `src/`
- a namespace package (no `__init__.py`) counts as a package
- a local `logging.py` -> `import logging` is local
- a local `logging` package without `handlers` -> `import logging.handlers` is unresolved
- `import os` -> stdlib
- `import requests` -> external
- `import app.missing` when `app` is local -> unresolved
- with `src/__init__.py`, `from src.app import x` (x is a name, not a module) -> `src.app`

## 10b. Phase 2 acceptance criteria

[C] Phase 2 is done when all of these tests in `tests/test_graph.py` pass:

- no cycle in a -> b -> c
- simple cycle a -> b -> c -> a
- self-import a -> a
- two separate cycles reported separately, in sorted order
- a dynamic edge never creates a cycle
- an unresolved, stdlib or external edge never creates a cycle
- a 5000-module chain finishes without RecursionError
- scanning twice gives byte-identical JSON including cycles
- one fixture project with a real cycle, end to end through the CLI

## 10c. Phase 3 acceptance criteria

[C] Phase 3 is done when all of these tests pass with `pytest -q`:

- Parser (`tests/test_java_parser.py`): valid code has no error; the line of the first syntax error is found.
- Modules (`tests/test_java_modules.py`): ids, roots, duplicate ids, folder mismatch, skipped files, and files that are broken, not UTF-8 or unreadable.
- Imports (`tests/test_java_imports.py`): every import form in section 7b, and all four classifications.
- Same package (`tests/test_java_same_package.py`): every way to use a class is found; comments, strings, own classes and type parameters give no edge; imports by name win over the same package, which wins over wildcard imports; two classes that use each other are a cycle.
- Both languages (`tests/test_scan.py`): a project with Python and Java gives exactly the expected JSON through the CLI; equal ids in two languages never make a cycle.

## 10d. Phase 4 acceptance criteria

[C] Phase 4 is done when all of these tests pass with `pytest -q`:

- Config (`tests/test_config.py`): a full config is read; every kind of mistake gives a clear message; a config cannot run code.
- Rules (`tests/test_rules.py`): allowed and forbidden layer dependencies; modules in no layer or in two layers; loops between modules and between packages; dynamic and unresolved edges never break a rule.
- CLI (`tests/test_rules_cli.py`): a sample project gives exactly the expected violations; `null` and the empty list are different; a wrong config exits 2; scanning twice gives byte-identical output.

## 10e. Phase 5 acceptance criteria

[C] Phase 5 is done when all of these tests pass with `pytest -q`, and the CI job `architecture` passes:

- Baseline (`tests/test_baseline.py`): fingerprints without line numbers, one per edge of a loop; a bigger loop is new; the file is sorted and stable; every kind of mistake gives a clear message.
- Commands (`tests/test_check_cli.py`): exact output and exit code without and with a baseline; only new violations fail; fixed ones give a note; no config or a broken baseline exits 2; `baseline update` is byte-identical when run twice.
- GitHub format (`tests/test_report.py`): exact annotations for the sample project, escaping, and the path prefix.

## 11. Open questions

None open. All earlier questions were answered by the owner and are logged in PROGRESS.md (D7 to D19, D32 to D38, D64).

## 12. Known limitations

- [C] SyntaxError line numbers can differ between Python versions for some errors, because the Python parser keeps improving its error reporting. `errors[].line` for a `SyntaxError` is therefore not fully version-independent. The test uses a simple case where all supported versions agree.
- [C] Java classes written with their full name in the code and without an import (`com.shop.Order o;`) give no edge. `Class.forName("...")` gives no `dynamic` edge.
- [C] `import module java.base;` (Java 25) is not known to the pinned grammar. It is reported as a `SyntaxError`, so that file gives no edges.
- [C] The same happens with a record pattern that has a dotted name, such as `case Shape.Circle(var r)` (Java 21).
- [C] A Java dependency that the source never names is not found, for example the type of `a.b()` in `a.b().c()`.
