# Progress

Status words: Planned, In progress, Implemented, Tested, Released.

## Current milestone

Phase 3: Java with Tree-sitter, including same-package references.

Status: Tested

Note: Phases 1 and 2 are also Tested.

## Phase status

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | Scanner, Python AST imports and resolution, deterministic JSON | Tested |
| 2 | Dependency graph and cycle detection | Tested |
| 3 | Java with Tree-sitter, including same-package references | Tested |
| 4 | YAML layers and architecture rules | Planned |
| 5 | `check` command, baseline with fingerprints, GitHub Action | Planned |
| 6 | Self-contained HTML report | Planned |
| 7 | Real-world testing, documentation, release | Planned |

## Decision log

| ID | Decision | Reason |
| --- | --- | --- |
| D1 | Phase 1 uses the Python standard library only, plus pytest for tests. | Fewer dependencies, easier install, nothing to audit. |
| D2 | One `external` class. RepoLens never checks which packages are installed. | Determinism: the output must not depend on the machine. |
| D3 | Local resolution wins over stdlib names. | A project file such as `logging.py` shadows the stdlib module at runtime, so the project file is the real dependency. |
| D4 | Source roots are `["src"]` if `./src` holds packages or `.py` files, else `["."]`. Replaced by D9. | Supports both the src layout and the flat layout with one simple rule. |
| D5 | MIT license. | Simple, permissive and widely understood. |
| D6 | The owner writes `src/repolens/python/resolver.py`. Replaced by D39. | The resolver is the core learning goal of Phase 1. |
| D7 | Classification order is local -> unresolved -> stdlib -> external. A local top-level name can only give local or unresolved. | Matches real Python, where a local package shadows the stdlib one. Fixes the `logging.handlers` case. |
| D8 | The stdlib list is frozen in `stdlib_names.py`: the union of Python 3.10 to 3.13. A test checks `sys.stdlib_module_names` is a subset. CI runs Python 3.10, 3.11, 3.12 and 3.13. | The output must not change with the Python version that runs RepoLens. |
| D9 | Roots are `["src", "."]` when `./src` qualifies, else `["."]`. Every `.py` file is scanned. A module id comes from the longest root that contains the file. Absolute imports try roots in list order. | Files outside `src/` (tests, scripts) are part of the project and need ids. |
| D10 | Errors store file, line and error type only, never the message. | Error messages change between Python versions. |
| D11 | Red CI on the resolver tests is accepted until `resolve()` exists. The owner opens the Phase 1 pull request only after the resolver passes. | The resolver is owner-written (D6), and tests must not be skipped. |
| D12 | Multi-line imports: evidence line is the statement's first line; text is the full statement from `ast.get_source_segment` with whitespace runs collapsed to one space. | Shows the whole import and stays on one line. |
| D13 | Edges that are identical in every field are removed. | Avoids noise without losing information. |
| D14 | Literal dynamic imports go through `resolve()` as absolute imports (level 0) to get a classification. Their kind stays `dynamic`. | One classification path for all imports, while keeping dynamic evidence separate. |
| D15 | `importlib.import_module(".x", package=...)` is recorded as an Observation with reason `relative dynamic import`. No edge in v1. | Resolving it needs the runtime value of `package`. |
| D16 | Folders and files with non-identifier names (for example `my-scripts`) are scanned. The module id uses the path parts as they are. | Every file is visible in the output, even if nothing can import it. |
| D17 | If the `-o` file cannot be written, exit 2 with a clear message on stderr. | Same exit code as other user input problems. |
| D18 | Non-local from-imports use the module part as the target (`from os import path` -> `os`). Local from-imports keep `pkg.name` if known, else `pkg`. | Checking whether a non-local name is a submodule would need the environment. |
| D19 | Observations sort by `(file, line, reason)`. Errors sort by `(file, line, type)`. | Deterministic output. |
| D20 | A small `python/analyzer.py` connects scanner, roots, extractor and resolver. `analyze()` takes an optional `resolve_fn`; tests that are not about resolution pass a stand-in resolver (`tests/helpers.py`). | Lets scanner, extractor, output and CLI be tested before `resolve()` exists, without skipping anything. |
| D21 | `model.py` adds two structures that SPEC.md section 5 does not list: `FileError(file, line, type)` and `ScanResult`. The extractor has its own `RawImport` record (the import as written, before resolution). | The `errors` list needs a shape, and resolution needs a clear input. |
| D22 | `detect_roots()` returns roots in resolution order (`["src", "."]`), not alphabetical order. | D9 says absolute imports try roots in list order, and alphabetical order would put "." first. |
| D23 | A root's own `__init__.py` (for example `src/__init__.py`) falls back to the next shorter root (id `src`). A top-level `./__init__.py` gets id `__init__`. Since D35, `src` is never a root when `src/__init__.py` exists, so the fallback only matters for `./__init__.py`. | Every file needs a non-empty id. |
| D24 | The scanner skips symbolic links to files as well as to folders. | A link can point outside the repository. |
| D25 | Dynamic imports are detected only as `importlib.import_module(...)` and `__import__(...)`, written with those exact names. A first argument that is not a non-empty string literal gives a `non-literal dynamic import` Observation. `__import__` with a level other than a literal 0 gives a `relative dynamic import` Observation. Evidence text for a dynamic import is the call expression. | Simple and predictable. Aliases such as `from importlib import import_module` would need name tracking. |
| D26 | The error `type` is the exception class name (`SyntaxError`, `IndentationError`, `TabError`, `UnicodeDecodeError`, `OSError`). A file with null bytes is reported as `SyntaxError` with line null on every Python version. Files with errors are still listed in `modules`. | Python 3.10 and 3.11 raise ValueError for null bytes, 3.12+ raise SyntaxError. |
| D27 | Sorting adds tie-breakers after the SPEC.md keys: edges by classification, evidence file and text; observations by text; errors with a null line first; modules by path. | The SPEC.md keys alone do not give a total order. |
| D28 | The CLI writes UTF-8 bytes (to `sys.stdout.buffer` or with `write_bytes`). | On Windows, text mode would turn `\n` into `\r\n` and may use a non-UTF-8 encoding. |
| D29 | The frozen stdlib list comes from CPython's `Python/stdlib_module_names.h` on the 3.10 to 3.13 branches (321 names, including private `_names`, as in `sys.stdlib_module_names`). The 3.11 list matched the running interpreter exactly. | Built from the source CPython itself uses, not from memory. |
| D30 | Test layout: the scanner test builds ignored folders in a temporary folder; `tests/fixtures` is excluded from pytest collection; the "no backslashes" test checks decoded JSON values, not raw text. | `.gitignore` would drop committed `.venv`/`build` fixtures; fixtures contain `test_*.py` and broken files; raw JSON writes a quote as `\"`. |
| D31 | CI uses `fail-fast: false` and runs on every push and pull request. | A failure on one Python version must not hide results on the others. |
| D32 | Owner approved: the "no backslashes" check runs on decoded JSON string values, not on the raw text. | Raw JSON writes a double quote as `\"`; that backslash is escaping, not data. |
| D33 | Owner decision: when two files map to the same module id, the file under the earlier root in the roots list wins. The other file is not a module, is not analysed, and is reported as `{file, line: null, type: "ShadowedModule"}`. | Same as Python's `sys.path` order. |
| D34 | Confirmed by the owner: within one root, a package's `__init__.py` wins over a module file with the same id (`app/auth/__init__.py` over `app/auth.py`). | Python's import system prefers the package folder. D33 does not cover two files under the same root, and the output needs one rule. |
| D35 | Owner decision: `./src` is a source root only if `src/__init__.py` does not exist. Otherwise `src` is a normal package and roots are `["."]`. | Projects that import `from src.app import x` would otherwise be unresolved. |
| D36 | Owner decision: the CLI checks the `-o` parent folder before scanning and exits 2 if it does not exist. I also added an exit 2 when `-o` points at an existing folder. A write error after the scan is still exit 2. | A typo in `-o` should not cost a full scan. |
| D37 | Owner decision: SyntaxError line numbers can differ between Python versions. Accepted as a known limitation (SPEC.md section 12, README.md). The test keeps a simple case. | The Python parser keeps improving its error positions. |
| D38 | Owner decision: `.gitattributes` with `* text=auto eol=lf`. Renormalizing changed no files (the index was already LF). | Fixtures and expected JSON must have LF on every machine, including Windows CI checkouts. |
| D39 | Owner decision: the agent writes `resolve()` instead of the owner. Replaces D6. The owner will study it through `docs/how-it-works.md`. | Saves credits. The learning goal moves to reading and explaining the code. |
| D40 | The resolver treats every module id AND every package above it as a local name (`app.core.db` also makes `app` and `app.core` local). This set is built once per scan: the analyzer passes `known_modules` as a frozenset and the resolver caches the result with `functools.lru_cache`. | This is how namespace packages count as packages. Without the cache, the set would be rebuilt for every import. |
| D41 | A relative import whose dots reach the root itself, not only above it, is unresolved (for example `from .. import x` in `app/service.py`, or `from . import x` in a top-level `main.py`). The target is the import as written, for example `..x`. | Python raises "attempted relative import beyond top-level package" in these cases, because the root is not a package. |
| D42 | A from-import with several names returns one pair per distinct target, in the order of the names. Repeats (for example two names that are both not modules) appear once. | Avoids duplicate pairs before the analyzer's own duplicate removal. |
| D43 | Owner decision: the graph uses only edges with classification `local` and kind `import` or `same_package`. Its nodes are the modules that appear in those edges. | Only resolved dependencies count for rules, and a cycle is a rule. A module with no counted edge can never be in a cycle. |
| D44 | Owner decision: a cycle is an SCC with more than one module, or one module that imports itself. SCCs are found with Tarjan's algorithm, written with an explicit stack (no recursion). Neighbours are visited in sorted order. | A recursive version fails near 1000 nested calls. Sorted order makes the walk deterministic. |
| D45 | Owner decision: JSON schema version 2 adds a top-level `cycles` key. Each cycle is `{"modules": [sorted ids], "edges": [counted edges inside the cycle, sorted like edges]}`. Cycles are sorted by their first module id. | Deterministic, and the edges show exactly which imports form the loop. |
| D46 | Cycles are computed at the end of the Python analyzer for now. `graph.py` itself only takes Edge objects, so in Phase 3 it can run once on Python and Java edges together. | Smallest change today, no lock-in for Phase 3. |
| D47 | `Cycle` is a new frozen dataclass in `model.py`, and `ScanResult` gets a `cycles` field. The edge sort key moved from `output.py` to `model.py` (`edge_sort_key`) so `graph.py` and `output.py` share one definition. | One sort order for edges everywhere. |
| D48 | The expected JSON for the SPEC example (`tests/fixtures/expected/flat_project.json`) and the top-level-key test in `tests/test_output.py` were updated for schema version 2. No other test was changed. | Required by D45: they check the exact output format. |
| D49 | Owner decision: `resolve()` types `known_modules` as `collections.abc.Set[str]` instead of `set[str]`. | The analyzer passes a frozenset (D40). `Set` is the read-only set type that both `set` and `frozenset` satisfy, so a type checker accepts both. |
| D50 | Owner decision: `scan --exclude PATTERN`, repeatable, matched with fnmatch against the repo-relative POSIX path. `*` also matches `/`. Excluded files are not modules. | Lets users skip nested sample projects such as `tests/fixtures`. |
| D51 | Exclusion uses `fnmatch.fnmatchcase` (case-sensitive everywhere), and runs right after the file walk, before source root detection. So `--exclude "src/*"` also stops `src` from being a root. | `fnmatch.fnmatch` ignores case on Windows only, which would make output depend on the machine. Excluding first means excluded files have no effect at all. |
| D52 | Owner decision: Java is parsed with two new required dependencies, pinned to exact versions: `tree-sitter==0.26.1` and `tree-sitter-java==0.23.5`. | The standard library has no Java parser. Both are MIT, have no other dependencies, and have prebuilt wheels for Windows, Linux and macOS. Exact pins keep the output the same on every machine. 0.26.1 is the newest `tree-sitter` that supports Python 3.10. Rejected: an optional extra (the output would depend on what is installed) and an own tokenizer (less precise, no syntax errors). |
| D53 | Owner decision: one `.java` file is one module. Its id is the `package` declaration plus the file name. `language_roots.java` lists the source roots worked out from each file's folder, sorted; resolution never uses them. A file whose folder does not match its package gets an Observation `package does not match folder`. | Java names classes from the declaration, not the folder, and folder layouts differ a lot between projects. |
| D54 | Owner decision: a wildcard import of a package in the repository (`import com.shop.model.*;`) gives an `import` edge only to the classes of that package the file uses, with the import statement as evidence. Classes no one uses give no edge. | An edge to every class would invent dependencies, and those can create false cycles. |
| D55 | Owner decision: Java imports are classified in Python's order (D7). Local: the longest part of the name that is a top-level class of the repository, and the target is the file that declares it. Unresolved: the package is in the repository, the class is not. Stdlib: the package is in the frozen JDK list. External: the rest. A static import points to the class, not the member. While implementing: the package ends before the first part that starts with an upper case letter. | `java.util.Map.Entry` alone does not say where the package ends, and the upper/lower case convention is followed almost everywhere. It only matters for classes that are not in the repository. |
| D56 | Owner decision: when two Java files get the same module id, the first path in sorted order wins. The others are `{file, line: null, type: "DuplicateModule"}` errors and are not analysed. | Happens with several build modules in one repository. "Shadowed" (D33) describes Python's `sys.path` order, which Java does not have. |
| D57 | Owner decision: `module-info.java` is skipped; `package-info.java` is a normal module. The scanner also ignores `target` and `.gradle` folders, for Python too. | `module-info.java` describes a Java module system unit, not a class. `target` and `.gradle` hold build output. |
| D58 | A Java file with a syntax error stays a module but gives no edges (owner decision, as D26). The line is that of the first ERROR or MISSING node. Added while implementing: a file that is not valid UTF-8 is treated the same way (`UnicodeDecodeError`, line null); a byte order mark is ignored; a file that cannot be read at all (`OSError`) is only an error, not a module. | Java files do not name their encoding, and UTF-8 is the javac default. Keeping broken files as modules means imports of them still resolve. Without its package declaration, an unreadable file has no known id. |
| D59 | Owner decision: a `same_package` edge is made when a file uses the name of a class from another file of its package: as a type, or in `N.method()`, `N.CONST`, `@N`, `N::m`. Same order as Java (JLS 6.4.1): own classes, imports by name, same package, wildcard imports. One edge per pair of files; the evidence is the first source line with the name. While implementing: names inside the file's own classes and type parameters are excluded for the whole file, not only where they are in scope. | Same-package classes need no import, so the use is the only trace. One edge per pair answers the question "does A depend on B" without hundreds of repeats. |
| D60 | The JDK list (`java/jdk_packages.py`, 294 packages) is the union of Java 8, 11, 17, 21 and 25. Different from the approved plan: 8, 11 and 17 come from `lib/ct.sym` of JDK 21 and 21 from its module exports, not from the API docs web pages. Only the packages added in 22 to 25 come from the official docs ("New API" page). | Reading the long web pages failed. `ct.sym` is the file `javac --release 8` itself uses, so it is exact and can be read by a script. It also covers JDK packages that the docs leave out, such as `sun.misc`. |
| D61 | Owner decision: a Java import that points to the importing file itself gives no edge. | A file always sees its own classes. Otherwise it would be reported as a cycle with itself (D44). |
| D62 | Owner decision: `scan.py` joins the Python and the Java result. Each language has its own graph and cycles, which replaces the idea in D46 of one shared graph. `language_roots` lists a language only if the scan found modules of it. The schema version stays 2. | Python and Java cannot import each other, and equal ids in both languages could otherwise look like a cycle. No JSON key was added, and the output for Python projects does not change. |
| D63 | Owner decision: not in Phase 3: `Class.forName("...")` as a dynamic edge, classes written with their full name without an import, and Java 25 `import module`. | Keeps the phase small. They are listed as known limitations in SPEC.md section 12. |
| D64 | Owner decision: the "no backslashes" rule covers paths and module ids only, not the text of evidence and observations. Narrows D32. The test now checks every path and id, for Python and Java projects, and a new test checks that a backslash in source text is kept. | The rule exists to keep Windows path separators out of the output. Evidence is a copy of the source line, so it is the same on every machine, and changing it would show code that is not in the file. |
| D65 | Owner confirmed the five Java rules that were added while implementing Phase 3 (`[A]` in SPEC.md, now `[C]`): UTF-8 and unreadable files (D58), where a package name ends (D55), a file's own class names count for the whole file (D59), dotted record patterns are a `SyntaxError`, and dependencies the source never names are not found. | They were not part of the approved plan, so they needed their own approval. |

## Verification log

| Date | Command | Result |
| --- | --- | --- |
| 2026-11-06 | `pytest -q` (Python 3.11.9, Windows) | 49 passed, 20 failed. All 20 failures are in `tests/test_resolver.py` and are the `NotImplementedError` from the resolver stub (expected, D11). |
| 2026-11-06 | `pytest -q` (Python 3.11.9, Windows), after D32 to D38 | 54 passed, 21 failed. All 21 failures are in `tests/test_resolver.py` and are the `NotImplementedError` from the resolver stub (expected, D11). |
| 2026-11-06 | `pytest -q` (Python 3.11.9, Windows), after implementing `resolve()` | 75 passed. No test was changed. |
| 2026-11-06 | `repolens scan .` on this repository | Exit 0. 38 modules, 99 edges (50 stdlib, 32 local, 17 external), 0 unresolved. 1 error (the intentionally broken fixture) and 2 observations (the dynamic-import fixtures). |
| 2026-11-06 | `pytest -q` (Python 3.11.9, Windows), after Phase 2 | 89 passed. The 5000-module chain and ring tests take about 0.03 s each. |
| 2026-11-06 | Tarjan cross-check (scratch script, not committed): 500 random graphs compared with a brute-force reachability method | All 500 matched. |
| 2026-11-06 | `repolens scan .` on this repository, schema 2 | Exit 0. 45 modules, 120 edges, 0 cycles. |
| 2026-12-19 | `pytest -q` (Python 3.11.9, Windows), after Phase 3 | 180 passed. No existing test was changed. |
| 2026-12-19 | Java parser on the JDK 21 sources (`src.zip`, 15356 files; scratch script, not committed) | 0 files with a wrongly reported syntax error. |
| 2026-12-19 | Java edges compared with `jdeps`, which reads the compiled classes (5 JDK modules, 709 files; scratch script, not committed) | `jdeps` lists 4754 dependencies inside the modules and RepoLens finds 4419 of them. Of the 335 others, 290 have a class name that the source never writes, 36 are written after a dot (mostly full names, see SPEC.md section 12), and 9 are a different class with the same short name. 81 extra edges: those looked at are real uses that the compiler drops (constants, annotations, unused imports). |
| 2026-12-19 | `repolens scan . --exclude "tests/fixtures/*"` on this repository | Exit 0. 36 modules, 0 cycles, 0 errors, 0 unresolved. |
| 2026-12-19 | `pytest -q` (Python 3.11.9, Windows), after D64 | 183 passed. `test_output_has_no_backslashes` was replaced by `test_paths_and_ids_have_no_backslashes` with the owner's approval. |
