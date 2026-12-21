# RepoLens

RepoLens is a command-line tool that reads the source code of a Python or Java project on your own machine and shows how its modules depend on each other. The goal is to help you keep your intended layers (for example controller -> service -> repository) and avoid import cycles, without writing custom architecture tests and without uploading your code anywhere.

## Status

Early development. Phases 1 to 6 work: scan Python and Java projects to JSON, report dependency cycles, check your own architecture rules, also in CI, and write an HTML report. Not stable yet.

## Usage

RepoLens is not on PyPI yet. Install it from a clone of this repository (Python 3.10 or newer):

```bash
pip install -e .
```

This also installs `tree-sitter` and `tree-sitter-java` to read Java code, and `PyYAML` to read your rules. You do not need a JDK.

Scan the project in the current folder and write the result to `graph.json`:

```bash
repolens scan . -o graph.json
```

Use `--exclude` (repeatable) to skip files, for example sample projects inside your tests. Patterns are matched against the path with `/` separators, and `*` also matches `/`:

```bash
repolens scan . -o graph.json --exclude "tests/fixtures/*"
```

The JSON lists the modules, every import with the file and line it came from (`edges`), and the import cycles. This is a real excerpt from scanning a small project where `app.a` imports `app.b`, `app.b` imports `app.c`, and `app.c` imports `app.a`:

```text
{
  "cycles": [
    {
      "edges": [
        {
          "classification": "local",
          "evidence": {
            "file": "app/a.py",
            "line": 1,
            "text": "from app import b"
          },
          "kind": "import",
          "source": "app.a",
          "target": "app.b"
        },
        ... (app.b -> app.c and app.c -> app.a)
      ],
      "modules": [
        "app.a",
        "app.b",
        "app.c"
      ]
    }
  ],
  "edges": [ ... ],
  ...
  "schema_version": 3,
  "violations": null
}
```

Each import is classified as `local`, `stdlib`, `external` or `unresolved`. Only local dependencies can form a cycle.

### Java

Java files are scanned by the same command. Every `.java` file is a module, named after its package and file name, for example `com.shop.order.Order`.

Java classes can use other classes of their own package without an import. RepoLens finds these uses in the code and reports them as edges of kind `same_package`:

```text
{
  "classification": "local",
  "evidence": {
    "file": "src/main/java/com/shop/order/Order.java",
    "line": 6,
    "text": "private List<OrderLine> lines;"
  },
  "kind": "same_package",
  "source": "com.shop.order.Order",
  "target": "com.shop.order.OrderLine"
}
```

Classes in one package often use each other, so expect more cycles in Java projects than in Python projects.

### Architecture rules

Put a file `repolens.yml` in the folder you scan (or use `--config FILE`). It names your layers and says which other layers each one may use:

```yaml
version: 1
layers:
  controller:
    modules: ["app.controller.*"]
    may_use: [service]
  service:
    modules: ["app.service.*"]
    may_use: [repository]
  repository:
    modules: ["app.repository.*"]
no_cycles: packages   # or: modules, off
```

`repolens scan` then lists every dependency that breaks a rule under `violations`. Here the controller skips the service layer:

```text
{
  "classification": "local",
  "evidence": {
    "file": "app/controller/web.py",
    "line": 1,
    "text": "from app.repository import orders"
  },
  "kind": "import",
  "rule": "layers",
  "source": "app.controller.web",
  "source_layer": "controller",
  "target": "app.repository.orders",
  "target_layer": "repository"
}
```

Without a rules file, `violations` is `null`. An empty list means the rules were checked and nothing is wrong. `scan` always exits 0 when the scan worked.

### Checking in CI

`repolens check` exits with 1 when a rule is broken, so it can stop a pull request:

```text
$ repolens check .
app/controller/web.py:1: layers: app.controller.web (controller) -> app.repository.orders (repository)
1 new violation.
```

An existing project often breaks its rules in many places already. Accept those for now with a baseline, and commit the file:

```bash
repolens baseline update .
```

This writes `repolens-baseline.json`. From then on `check` fails only on new violations. The file has no line numbers, so editing code does not break it. When you fix an accepted violation, `check` reminds you to run `baseline update` again, so the list only gets shorter.

On GitHub, use the action. New violations then show on their line in the pull request:

```yaml
- uses: actions/checkout@v4
- uses: Yash-Maithani/Repolens@main
  with:
    exclude: |
      tests/fixtures/*
```

Other inputs: `path`, `config`, `baseline`, `python-version` and `report`. There is no version tag before the first release, so pin a commit hash instead of `main` if you need the same version every time. RepoLens checks itself this way: see `repolens.yml`, `repolens-baseline.json` and the `architecture` job in `.github/workflows/test.yml`.

To keep the HTML report of each run, set `report` to a file name and upload that file. `if: ${{ !cancelled() }}` uploads it also when the check failed, which is when you want to read it. The report does not change the check result.

```yaml
- uses: actions/checkout@v4
- uses: Yash-Maithani/Repolens@main
  with:
    report: repolens-report.html
- uses: actions/upload-artifact@v4
  if: ${{ !cancelled() }}
  with:
    name: repolens-report
    path: repolens-report.html
```

The report is then a download on the run's summary page.

### HTML report

`repolens report` writes everything RepoLens found into one HTML file that you can open from disk, send to a colleague or keep as a CI artifact:

```bash
repolens report . -o report.html --exclude "tests/fixtures/*"
```

It takes the same `--config`, `--baseline` and `--exclude` options as `check`, and exits with 0 when the file is written (2 for bad input). [`docs/example-report.html`](docs/example-report.html) is the report of the sample project in `tests/fixtures/rules_project`; download it and open it in a browser.

The report shows, in this order:

- a summary with the real counts: modules per language, dependencies, cycles, violations and problems;
- the violations, with rules only: new ones first, then the ones in the baseline;
- the cycles between modules and the loops between packages, with the import lines that form them;
- a map with one box per package and arrows labelled with the number of dependencies. With rules, the rows are your layers. Loop arrows are red and say "(cycle)"; arrows with a violation are orange and dashed. Click a box, or press Enter on it, to list its modules and dependencies. Above 300 packages the map is left out, because it would be unreadable; the tables stay;
- a table of all modules, sortable by each column;
- what RepoLens could not understand: unresolved imports, files with errors, and observations such as an import whose name is computed at run time.

The file needs no internet connection and loads nothing from the web. It contains your module names, file paths and import lines, so share it only with people who may see that code. Without JavaScript the tables and the map still show; sorting, search and the side panel need it.

## What RepoLens will not do

- No AI.
- No runtime analysis. RepoLens does not run your code.
- Static imports only. Dynamic imports such as `importlib.import_module(...)` are recorded separately and are never treated like normal imports.
- No cloud service and no account. Everything runs locally.

## Known limitations

- For a file with a syntax error, the reported line number can differ between Python versions, because newer versions of Python report some syntax errors on a different line.
- Test helper imports that rely on pytest's `sys.path` (for example `from helpers import x` inside `tests/`) show as `external`, because RepoLens only sees the source roots, not the paths pytest adds at run time.
- Java classes written with their full name in the code (`com.shop.Order o;`, without an import) are not found.
- Java syntax that the parser does not know yet is reported as a `SyntaxError`, and that file gives no edges. Known cases are `import module ...;` (Java 25) and record patterns with a dotted name, such as `case Shape.Circle(var r)` (Java 21).

## License

MIT. See [LICENSE](LICENSE).
