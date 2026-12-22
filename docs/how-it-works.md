# How RepoLens works

A short guide for reading the code. Every example below comes from a real test.

## 1. The resolver in 6 steps

File: `src/repolens/python/resolver.py`. The resolver gets one import and returns where it points and what kind of target it is.

**Step 1. Collect the local names.** Take every module id in the repository and add every package above it. This is how a folder without `__init__.py` (a namespace package) still counts as a package.

- Files `main.py`, `ns/mod.py` -> local names `main`, `ns`, `ns.mod`.
- So `from ns import mod` -> `("ns.mod", local)` (test `test_namespace_package_counts_as_package`).

**Step 2. Absolute or relative?** If the import has no leading dots (`level` is 0), the module part is already the full name. Go to step 5.

- `import app.auth` -> name `app.auth`.

**Step 3. Find the importer's package.** For a normal file, drop the last part of its id. An `__init__.py` is its own package.

- `app/auth/service.py` (id `app.auth.service`) -> package `app.auth`.
- `app/auth/__init__.py` (id `app.auth`) -> package `app.auth`, so `from . import x` -> `("app.auth.x", local)` (test `test_from_dot_import_inside_init_uses_that_package`).

**Step 4. Go up one package for each extra dot.** One dot means "this package", two dots mean "the parent". Then add the module part, if there is one. If the dots climb past the top, the import is unresolved.

- `from ..core import y` in `app/auth/service.py`: `app.auth` -> up one -> `app`, add `core` -> `app.core` (test `test_from_dot_dot_core_import_resolves_two_levels_up`).
- `from ... import x` in `app/service.py`: package `app`, three dots need two steps up, but only one part exists -> `unresolved` (test `test_relative_import_above_root_is_unresolved`).

**Step 5. Handle each name of a from-import.** Try `base.name`. If that is a local module, use it. Otherwise the name is something defined inside `base` (a function or a class), so use `base`.

- `from app import auth` with `app/auth.py` -> `("app.auth", local)` (test `test_from_package_import_existing_module`).
- `from app import auth` with only `app/other.py` -> `("app", local)` (test `test_from_package_import_name_that_is_not_a_module`).
- `from os import path` -> `os.path` is not local, so use `os` -> `("os", stdlib)` (test `test_from_non_local_module_uses_module_part_only`).

**Step 6. Classify the name.** Check in this order and stop at the first match: local, unresolved, stdlib, external.

- `import app.missing` while `app` is local -> `unresolved` (test `test_import_missing_module_of_local_package_is_unresolved`).
- `import os` -> `stdlib` (test `test_import_os_is_stdlib`).
- `import requests` -> `external` (test `test_import_requests_is_external`).

## 2. Why the order is local, unresolved, stdlib, external

- **Local first.** Python looks in your project before the standard library. A file `logging.py` in your project hides the real `logging` module. So `import logging` is local (test `test_local_logging_module_wins_over_stdlib`).
- **Unresolved second.** If the first part of the name is yours, Python will never look in the standard library for the rest. With a local `logging/` package and no `logging/handlers.py`, `import logging.handlers` fails at runtime. Calling it stdlib would hide a real bug, so it is unresolved (test `test_local_logging_package_without_handlers_is_unresolved`).
- **Stdlib third.** The name is not ours, and it is in the frozen stdlib list. The list is frozen so the answer is the same on every Python version.
- **External last.** Everything else. RepoLens never checks what is installed, so the result never depends on the machine.

## 3. Tarjan's algorithm, step by step

File: `src/repolens/graph.py`. Example: `a -> b -> c -> a` (test `test_simple_cycle`).

The algorithm walks the graph once. For each module it remembers two numbers:

- **index**: the order in which the module was first visited.
- **low**: the smallest index this module can reach through modules that are still open (on the stack).

When a module is finished and its `low` equals its own `index`, it is the start of a group. Every module above it on the stack belongs to that group.

| Step | What happens | index | low | Stack |
| --- | --- | --- | --- | --- |
| 1 | Visit `a` | a=0 | a=0 | a |
| 2 | `a` points to `b`, not visited yet: visit `b` | b=1 | b=1 | a, b |
| 3 | `b` points to `c`, not visited yet: visit `c` | c=2 | c=2 | a, b, c |
| 4 | `c` points to `a`, which is on the stack: a loop. `low[c] = min(2, index[a]=0)` | | c=0 | a, b, c |
| 5 | `c` is finished. `low[c]=0` is not `index[c]=2`, so `c` is not a start. Pass it up: `low[b] = min(1, 0)` | | b=0 | a, b, c |
| 6 | `b` is finished. `low[b]=0` is not `index[b]=1`. Pass it up: `low[a] = min(0, 0)` | | a=0 | a, b, c |
| 7 | `a` is finished. `low[a]=0` equals `index[a]=0`: `a` starts a group. Pop until `a` | | | (empty) |

Result: one group `{a, b, c}`. It has more than one module, so it is a cycle.

Why no recursion: the usual version calls itself once per module along a path. Python stops at about 1000 nested calls. RepoLens keeps its own list of "where was I" entries instead, so a chain of 5000 modules works (test `test_5000_module_chain_without_recursion_error`).

## 4. Java: what is different

Files: `src/repolens/java/`. The steps are the same as for Python (find files, extract, resolve, find cycles), with three differences.

**The id comes from inside the file.** Python names a module after its path. Java names a class after its `package` line, so RepoLens must read every file before it knows the list of modules (`modules.py`).

- `src/main/java/com/shop/Order.java` with `package com.shop;` -> `com.shop.Order` (test `test_id_is_package_plus_file_name`).

**A class is not always its own file.** `import com.shop.order.Order.Line;` names a class inside `Order`. The resolver keeps a table from every top-level class to its file. It looks up the whole name, and then drops parts from the end until something matches (`resolve_import` in `resolver.py`).

- `com.shop.order.Order.Line` is not in the table -> try `com.shop.order.Order` -> found, local.
- `com.shop.order.Missing` -> nothing matches, but `com.shop.order` is our package -> unresolved.
- `java.util.List` -> nothing matches, `java.util` is in the JDK list -> stdlib.

**Some dependencies have no import.** Classes of the same package see each other directly, so RepoLens looks at the names used in the code. Example, `shop/Main.java`:

```java
package shop;
import model.*;
class Main { Order o; User u; String s; }
```

The extractor lists the used names: `Order`, `User`, `String`. For each one, `resolve_uses` asks the same questions as Java, in the same order:

| Name | Declared in this file? | Imported by name? | In my package? | In a wildcard import? | Result |
| --- | --- | --- | --- | --- | --- |
| `Order` | no | no | yes, `shop/Order.java` | | `same_package` edge |
| `User` | no | no | no | yes, `model/User.java` | `import` edge |
| `String` | no | no | no | no | no edge |

The order matters. If `shop` had its own `User`, it would win over `import model.*;` (test `test_same_package_wins_over_a_wildcard_import`).

**A class can be written with its full name.** `com.shop.Order o;` needs no import and can point to any package. The extractor lists every name with dots, and `resolve_full_names` looks each one up in the same table as an import, dropping parts from the end. Example, `app/Main.java` in a project with the class `shop.Order`:

| Code | Tried | Result |
| --- | --- | --- |
| `shop.Order o;` | `shop.Order` | `qualified` edge |
| `shop.Order.Line l;` | `shop.Order.Line`, then `shop.Order` | `qualified` edge to `shop.Order` |
| `shop.Order.MAX` | `shop.Order.MAX`, then `shop.Order` | `qualified` edge to `shop.Order` |
| `shop.Order.MAX`, and the file has a variable `shop` | nothing | no edge: `Order` is a field of that variable |
| `java.util.List l;` | `java.util.List`, then `java.util` | no edge: not a class of this project |

Only an expression such as `shop.Order.MAX` can mean a variable. In a type, such as `shop.Order o;`, Java never looks for variables, so there a variable changes nothing (test `test_a_type_is_never_a_variable`). This step runs last: a class that already has an edge from this file gets no second one.

**Why a parser and not a text search?** The word `Order` also appears in comments, in strings and in names like `Map.Order`. Tree-sitter turns the file into a tree in which every word has a role, and RepoLens only takes the roles that mean "this is a class" (the `_NAMES` query in `extractor.py`, test `test_names_that_are_not_the_class_give_no_edge`).

## 5. Checking your rules

Files: `src/repolens/config.py` reads `repolens.yml`, `src/repolens/rules.py` checks it.

**Layers.** Each module is put in a layer by its id. Then RepoLens looks at every edge between two layers and asks: is the target layer in the `may_use` list of the source layer? Example from `tests/fixtures/rules_project`:

| Edge | Layers | Allowed? |
| --- | --- | --- |
| `app.controller.web` -> `app.service.checkout` | controller -> service | yes, it is in `may_use` |
| `app.controller.web` -> `app.repository.orders` | controller -> repository | no: it skips the service layer |
| `app.repository.orders` -> `app.service.prices` | repository -> service | no: repository may use nothing |

The list says what is allowed, not what is forbidden. So a dependency nobody thought of is reported too.

**Loops between packages.** In the same project, `service.checkout` uses `repository.orders`, and `repository.orders` uses `service.prices`. No module gets back to itself, so there is no cycle of modules. But the two packages need each other. `check_cycles` finds this by replacing every module with its package and running the same algorithm as in section 3 (test `test_no_cycles_packages`).

## 6. The baseline

File: `src/repolens/baseline.py`.

A baseline only works if an old violation is recognised after the code changes. So it stores what the violation IS, not where it is: rule, source, target and edge kind (a fingerprint). Add two lines at the top of `web.py`, and the violation moves from line 1 to line 3, but its fingerprint stays the same (test `test_only_new_violations_fail`).

A loop has one fingerprint per edge, and it counts as known only if every edge is in the baseline. RepoLens itself shows why. Its packages `repolens`, `repolens.java` and `repolens.python` need each other, and `repolens-baseline.json` accepts this loop with its 13 edges. If someone adds a 14th edge, the loop gets worse, and `check` fails (test `test_a_bigger_loop_is_new`).

## 7. The map in the HTML report

File: `src/repolens/layout.py`. The report draws one box per package and an arrow for each pair of packages with dependencies between them. Where each box goes is computed in Python, not in the browser, so the same project always gives the same picture, and the tests can check it. The method is the classic layered drawing (Sugiyama), in four steps.

Example: five packages (test `test_layout_of_a_known_small_graph`).

| Arrow | Meaning |
| --- | --- |
| `web -> catalog`, `web -> billing` | the web front end uses the catalog and billing |
| `api -> billing` | the API uses billing |
| `billing -> db` | billing uses the database package |
| `catalog -> db`, `db -> catalog` | catalog and db use each other: a loop |

**Step 1: collapse loops.** `catalog` and `db` reach each other, so they are one block, named after its smallest id, `catalog`. This uses the same Tarjan algorithm as section 3. What is left has no loops, so every arrow can point down.

**Step 2: rows by longest path.** A block that depends on nothing outside itself has height 0. Every other node is one higher than the highest block it depends on:

| Node | Depends on | Height | Row |
| --- | --- | --- | --- |
| `catalog`, `db` | only each other | 0 | 2 (bottom) |
| `billing` | `db` (0) | 1 | 1 |
| `web` | `catalog` (0), `billing` (1) | 2 | 0 (top) |
| `api` | `billing` (1) | 2 | 0 (top) |

`web -> catalog` skips row 1. It gets a **waypoint** `W` there: a small invisible node, so the arrow becomes `web -> W -> catalog`, and step 3 makes room for it next to the boxes of row 1 instead of drawing it through them.

**Step 3: order inside each row.** Each row starts in sorted order, with the members of a block together: `[api, web]`, `[W, billing]`, `[catalog, db]`. Positions are centered on 0, so two nodes stand at -1/2 and 1/2. Then each node moves to the average position (the barycenter) of its neighbours in the rows already placed. A sweep goes down (each row looks at the row above) and then up (each row looks at the row below):

| Sweep | Row | Barycenters | New order |
| --- | --- | --- | --- |
| down | 1 | `billing`: (`web` 1/2 + `api` -1/2) / 2 = 0; `W`: `web` = 1/2 | `[billing, W]` |
| down | 2 | `db`: `billing` = -1/2; `catalog`: `W` = 1/2. The block stays together | `[db, catalog]` |
| up | 1 | `billing`: `db` = -1/2; `W`: `catalog` = 1/2 | no change |
| up | 0 | `api`: `billing` = -1/2; `web`: (`billing` -1/2 + `W` 1/2) / 2 = 0 | no change |

The second round changes nothing, so it stops (after at most four rounds in any case). When two nodes have the same barycenter, the sorted id decides, so the input order never matters. All averages are exact fractions (`fractions.Fraction`), never floats, so no rounding can differ between machines.

Averages do not find every improvement. So at the end, each pair of neighbours in a row is compared as it stands and swapped: if the swap gives fewer crossings, it stays. Only the arrows of those two boxes have to be counted, because no other pair of arrows changes. Every swap that stays makes the total smaller, and the total cannot go below zero, so this always ends. In this example there is nothing to swap.

**Step 4: coordinates.** Box widths come from the label length. Each row is centered, rows are 112 pixels apart, and every number is a whole pixel. Each arrow gets its own start and end point on the box, so arrowheads do not pile up, and is drawn as a smooth curve through its waypoints. Its number goes at the first spot along the curve that covers no box and no other label.

```text
row 0:      api        web
              \       /   \
row 1:        billing      W
                 |          \
row 2:          db  <-->  catalog
```

With a `repolens.yml`, step 2 is skipped: the rows are your layers, in the order of the file, plus a last row "not in a layer". A package with modules in two layers gets a box in each.

## 8. Read the code in this order

1. `src/repolens/model.py`: the data structures everything else uses.
2. `src/repolens/scanner.py`: finds the `.py` and `.java` files.
3. `src/repolens/python/roots.py`: source roots and module ids.
4. `src/repolens/python/extractor.py`: reads the imports from one file.
5. `src/repolens/python/resolver.py`: section 1 of this guide.
6. `src/repolens/python/analyzer.py`: connects the steps above into one scan.
7. `src/repolens/graph.py`: section 3 of this guide.
8. `src/repolens/output.py`: turns the result into sorted JSON.
9. `src/repolens/java/`: `parser.py`, `extractor.py`, `modules.py`, `resolver.py`, then `analyzer.py`. Section 4 of this guide.
10. `src/repolens/config.py` and `src/repolens/rules.py`: section 5 of this guide.
11. `src/repolens/scan.py`: joins the Python and the Java result and checks the rules.
12. `src/repolens/baseline.py` and `src/repolens/report.py`: section 6 of this guide, and what `check` prints.
13. `src/repolens/layout.py`: section 7 of this guide.
14. `src/repolens/html_report.py`, then `src/repolens/templates/`: the HTML report, its CSS and its small script.
15. `src/repolens/cli.py`: the commands.
16. `tests/test_resolver.py`, `tests/test_graph.py`, `tests/test_java_same_package.py`, `tests/test_java_full_names.py` and `tests/test_layout.py`: the examples used in this guide.
